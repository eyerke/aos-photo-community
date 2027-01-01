import { spokenVersions } from "./studioTakes.ts"

export type LightCue = "highlights" | "shadows" | "colorHighlights" | "colorShadows"
export type Reading = Record<"RGB" | "Red" | "Green" | "Blue", [number, number]>
export type Trial = {
  frame: string
  ticket: string
  before: Reading
  after: Reading
  changes: Record<string, number>
  current: string
  proposed: string
  reasons: LightCue[]
  strength?: number
  take?: number
  adjusted?: boolean
  initial?: Pick<Trial, "proposed" | "changes">
  secondsLeft?: number
  batch?: { reading: Reading; reasons: LightCue[] }
}
export const cueLabel: Record<LightCue, string> = {
  highlights: "Bright areas",
  shadows: "Shadows",
  colorHighlights: "Bright colors",
  colorShadows: "Dark colors",
}

export function cueText(item: Trial, cue: LightCue) {
  const position = cue.toLowerCase().endsWith("shadows") ? 0 : 1
  const keys = ["Red", "Green", "Blue"] as const
  const source = item.batch?.reading ?? item.after
  const increase = (key: keyof Reading) => source[key][position] - item.before[key][position]
  const channel = cue.startsWith("color")
    ? keys.reduce((a, b) => (increase(a) >= increase(b) ? a : b))
    : "RGB"
  const reading = (value: Reading) => Number(value[channel][position].toFixed(2)) + "%"
  return (
    cueLabel[cue] +
    (channel === "RGB" ? "" : " · " + channel) +
    " · " +
    reading(item.batch?.reading ?? item.before) +
    " → " +
    reading(item.after)
  )
}

function normalize(text: string) {
  return text
    .toLowerCase()
    .trim()
    .replace(/[?.!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|studio|hey)[, ]+)+/, "")
}

export function individualQuestion(text: string) {
  return /^(?:(?:let me|can i|i want to) )?(?:choose|pick|compare|review|try|mix|use) (?:(?:a|the|different|my|these|a different) )?versions? (?:per (?:photo|image|shot|frame)|(?:for|on) (?:each|every) (?:photo|image|shot|frame)|photo by photo|one at a time|individually)$/.test(
    normalize(text),
  )
}

export function resumeQuestion(text: string) {
  return /^(?:(?:resume|continue|reopen|go back to|pick up) (?:(?:my|this|the|our) )?(?:saved |unfinished |last )?(?:photo |edit |batch )?review|(?:pick up|continue) where (?:we|i) left off)$/.test(
    normalize(text),
  )
}

// In the single-photo editor, "version two and a little warmer" means
// a fresh adjustment to version two. Never interpret it as approval.
export function photoRequest(text: string, available: number[]) {
  const request = spokenVersions(normalize(text))
  const match = request.match(
    /^(?:(?:show me|try|use|preview|switch to) )?(?:the )?(?:version|preview|take) #?(\d{1,2})(?:(?:,? (?:and|but|with|plus) |, )(.+))?$/,
  )
  if (!match) return { correction: text.trim() }
  const take = Number(match[1])
  if (!available.includes(take)) throw Error("Choose a version available for this set.")
  return { take, correction: match[2] || "" }
}

export function versionCount(photos: Trial[]) {
  const sizes = new Map<number, number>()
  for (const { take } of photos) if (take) sizes.set(take, (sizes.get(take) || 0) + 1)
  return [...sizes]
    .sort(([a], [b]) => a - b)
    .map(([take, count]) => "Version " + take + " × " + count)
    .join(" · ")
}

export function proofQuestion(text: string) {
  const q = normalize(text)
  return /^(?:(?:check|review|preview|compare|show me|look at) (?:all (?:of )?(?:these|them|the photos|the edits|the previews)|every (?:edit|preview|photo|shot|frame)|(?:the |this |my )?(?:whole |entire )?(?:edit set|batch|set|contact sheet|proof sheet|edit previews))|(?:show me |find |flag )(?:the )?(?:risky (?:edits|photos)|photos with (?:clipping|lost detail))|which (?:ones|edits|photos) (?:might|could|will) (?:clip|lose detail)|check (?:these|the set|all|this edit|them) for (?:clipping|lost detail))(?: before (?:i |we |you )?(?:apply|applying|saving)(?: this| them| it)?)?$/.test(
    q,
  )
}
