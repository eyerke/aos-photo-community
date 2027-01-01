import { detailQuestion } from "./studioDetail.ts"

export type Part = "face" | "cheek" | "background" | "light" | "dark" | "sky" | "whole" | "auto"
export type Box = { left: number; top: number; right: number; bottom: number }
export type Edge = { end: "white" | "black"; channel: string; was: number; now: number; gentle?: number }
export type Measurement = {
  before: number
  after: number
  colorShift: number
  redGreen: number
  yellowBlue: number
  compressed: boolean
  spreadBefore: number
  spreadAfter: number
  edges: Edge[]
}
export type Feature = {
  kind: string
  label: string
  area: Box | null
  proposed: Measurement
  gentle?: Measurement
}
export type Critique = {
  frame: string
  current: string
  proposed: string
  areas: Feature[]
  review?: { people: { face: number; cheek: number | null }[]; detailRisks: number[] }
  attention: number
  unavailable: string[]
  changed: { percentChangedBy4: number }
  alternative?: { image: string; ticket: string; strength: number; changes: Record<string, number> }
}

export function critiqueQuestion(text: string): Part | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[?.!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|studio|could you|can you|hey)[, ]+)+/, "")
  if (
    /^(?:critique|check|review|assess|double[ -]check|give me feedback on) (?:this|my|that|the|your|this proposed) (?:edit|preview|proposal|look|adjustment)(?: before (?:saving|applying|i (?:save|apply)(?: it)?))?$/.test(
      q,
    ) ||
    /^(?:how (?:does (?:it|this|that|this edit|my edit) look|did (?:i|we) do)|what (?:would you change|should i (?:try|consider|check) next|should i check before (?:i )?(?:save|saving|applying)|did (?:it|this|that) change)|is (?:this|that|it) too much|did (?:we|i|you) (?:go too far|overdo it)|any (?:issues|concerns|problems) with (?:this|that)(?: edit)?)$/.test(
      q,
    )
  )
    return "auto"
  // A named garment is a request to check a possible sample. The photographer
  // verifies the outline. Never infer a garment from the global histogram.
  const detail = q.match(
    /^(?:check|how does|did (?:i|we|that|this) (?:blow out|clip|lose detail in|crush the blacks in)|is there still detail in|what did (?:this|that) do to) (?:the |her |his |their )?(sky|(?:white |light )?(?:dress|gown)|(?:black |dark )?(?:suit|tux|tuxedo)|light fabric|dark fabric)(?: look)?(?: (?:with|after|in) (?:this|that|the) edit)?$/,
  )
  // Existing clipping checks open the movable spot meter on the pending edit.
  if (detail && !detailQuestion(q)) {
    const name = detail[1]
    if (name === "sky") return "sky"
    return /^(?:white |light )?(?:dress|gown)$/.test(name) || name === "light fabric" ? "light" : "dark"
  }
  const m = q.match(
    /^(?:how (?:do|does) |what did (?:that|this|the edit) do to |check )(?:the |their |his |her )?(skin(?: tones?)?|faces?|background)(?: look| change)?(?: (?:with|after|in) (?:this|that|the) edit)?$/,
  )
  if (m) return m[1].startsWith("skin") ? "cheek" : m[1].startsWith("face") ? "face" : "background"
}

export function flaggedArea(row: Feature) {
  return row.proposed.compressed || row.proposed.edges.length > 0
}

// Pair by the in-frame number, never array position. Some faces lack a cheek.
export function reviewPeople(areas: Feature[], review?: Critique["review"]) {
  return areas.flatMap((row, face) => {
    if (row.kind !== "face" || !row.area) return []
    const pair = review?.people.find((p) => p.face === face)
    const cheek = pair
      ? (pair.cheek ?? -1)
      : areas.findIndex(
          (a) => a.kind === "cheek" && a.area && a.label === row.label.replace(/^Face/, "Cheek"),
        )
    return [{ face, cheek, box: row.area, label: row.label }]
  })
}

export function priority(report: Critique, focus: Part) {
  if (focus === "auto") return report.attention
  const people = reviewPeople(report.areas, report.review)
  if (focus === "cheek" || focus === "face") {
    if (people.length > 1) return -1
    if (people.length === 1) {
      const { face, cheek } = people[0]
      return focus === "cheek" && cheek >= 0 ? cheek : face
    }
  }
  const matching = report.areas.map((row, i) => ({ row, i })).filter((x) => x.row.kind === focus)
  return matching.find((x) => flaggedArea(x.row))?.i ?? matching[0]?.i ?? 0
}

export function sampleName(part: Part) {
  if (part === "light") return "light fabric"
  if (part === "dark") return "dark fabric"
  if (part === "sky") return "the sky"
  if (part === "background") return "the background"
  return part === "cheek" ? "a cheek" : "a face"
}

export function colorDirection(m: Measurement) {
  const x = m.redGreen,
    y = m.yellowBlue
  if (Math.abs(x) >= Math.abs(y)) return x > 0 ? "redder" : "greener"
  return y > 0 ? "more yellow" : "bluer"
}

export function edgeDescription(edge: Edge) {
  return edge.channel === "RGB"
    ? "near " + edge.end
    : "near the " +
        (edge.end === "white" ? "top" : "bottom") +
        " of the " +
        edge.channel.toLowerCase() +
        " channel"
}
export function ink(n: number) {
  return n > 0 && n < 0.01 ? "<0.01%" : Number(n.toFixed(2)) + "%"
}

export function finding(row: Feature, soft: boolean, areas: Feature[] = [], plain = false) {
  const m = soft && row.gentle ? row.gentle : row.proposed
  const delta = m.after - m.before
  const edge = [...row.proposed.edges].sort(
    (a, b) => Number(b.channel === "RGB") - Number(a.channel === "RGB") || b.now - b.was - (a.now - a.was),
  )[0]
  if (edge) {
    if (plain) {
      const highlight = edge.end === "white"
      const side = highlight ? "bright" : "dark"
      const tip =
        row.kind === "face" || row.kind === "cheek"
          ? "Check the color on this face."
          : row.kind === "light" || row.kind === "dark"
            ? "Look for the folds in the fabric."
            : "Look for detail you want to keep."
      if (edge.channel === "RGB")
        return (
          (soft
            ? "Fewer " + side + " areas blend into " + edge.end + ". "
            : "Some " + side + " areas may blend into solid " + edge.end + ". ") + tip
        )
      const color = edge.channel.toLowerCase()
      return (
        (soft
          ? "The gentler edit pushes fewer " + color + " tones to their limit. "
          : "Some " +
            color +
            " tones are reaching their limit in the " +
            (highlight ? "highlights" : "shadows") +
            ". ") + tip
      )
    }
    if (soft && edge.gentle !== undefined)
      return (
        "The gentler edit leaves " +
        ink(edge.gentle) +
        " of this area " +
        edgeDescription(edge) +
        ", down from " +
        ink(edge.now) +
        " in the proposal."
      )
    return (
      "Pixels " +
      edgeDescription(edge) +
      " rose from " +
      ink(edge.was) +
      " to " +
      ink(edge.now) +
      ". Check whether you still see the detail you want."
    )
  }
  if (row.proposed.compressed) {
    if (soft)
      return "The gentler edit separates these tones more clearly. Compare the texture in both versions."
    return (
      "The " +
      (delta > 0 ? "bright" : "dark") +
      " tones here are closer together. Check whether the fine texture is still visible."
    )
  }
  const statements = []
  if (Math.abs(delta) >= 8) statements.push(delta > 0 ? "brighter" : "darker")
  if (m.colorShift >= 7) statements.push(colorDirection(m))
  if (!statements.length)
    return "The middle tones and color stayed close here. Check texture and fine detail by eye."
  if (row.kind === "face" && m.colorShift < 7 && Math.abs(delta) >= 8) {
    const region = areas.find((a) => a.kind === "background")
    const bg = soft ? region?.gentle : region?.proposed
    if (bg) {
      const change = bg.after - bg.before
      const direction = delta > 0 ? "brighter" : "darker"
      if (Math.abs(change) < 5)
        return (
          "The face looks " + direction + ". The background sample stayed close to its original brightness."
        )
      if (change * delta < 0)
        return (
          "The face looks " +
          direction +
          " while the background sample looks " +
          (delta > 0 ? "darker." : "brighter.")
        )
      if (Math.abs(change - delta) < 7)
        return "The face and the background sample both look " + direction + " by about the same amount."
      return Math.abs(change) > Math.abs(delta)
        ? "Both look " + direction + ", especially the background. Check where your eye goes first."
        : "The face became " + direction + " than before, with a smaller change in the background sample."
    }
  }
  return (
    "This area looks " +
    statements.join(" and ") +
    ". " +
    (m.colorShift >= 7
      ? "Keep the shift if it suits the light."
      : "Compare the light with the rest of the photo.")
  )
}
