import { fresh, reusable, type Entry, type Seed } from "./studioConversations.ts"
import type { SourceVersion } from "./studioBorrow.ts"
import type { Frame } from "./studioTools.ts"

export type Capture = {
  seed: Seed
  source: Frame
  title: string
  prompt?: string
  layers?: SourceVersion[]
  image: string
}

export function assistantRequest(raw: string) {
  const text = raw
    .trim()
    .replace(/^(?:(?:could you|please|can you) )+/i, "")
    .replace(/[.!?]+$/, "")
    .replace(/\s+/g, " ")
  if (/^(?:use|save) (?:this|that|the) (?:assistant|agent)\b/i.test(text)) return
  const m = text.match(
    /^(?:(?:make|save|turn|keep|use|create) (?:this|that|the)(?: (?:edit|preview|look|version|style|adjustments?))? (?:(?:as|into) )?(?:my |a |an )?(?:new |custom |reusable )?(?:assistant|agent)|(?:create|make|save) (?:me )?(?:a |an |my )?(?:new |custom |reusable )?(?:assistant|agent) (?:from|for|based on) (?:this|that)(?: (?:edit|preview|look|version|style))?)(?: (?:named|called) (.+))?$/i,
  )
  if (!m) return
  return { title: (m[1] || "").trim().replace(/^["“](.+)["”]$/, "$1") }
}

export function captureSeed(
  changes: Record<string, number>,
  held: string[],
  origin: Seed["origin"],
): Seed | undefined {
  if (!reusable(changes)) return
  const moves = Object.fromEntries(Object.entries(changes).filter(([key]) => !held.includes(key)))
  if (!Object.keys(moves).length) return
  return { v: 1, origin, changes: moves, held: [...new Set(held)] }
}

// No inherited brief, examples, message text, file names or approvals can be
// copied to a reusable assistant. It may later be linked to another shoot.
export function assistantFrom(id: string, title: string, seed: Seed): Entry {
  const name = title.trim()
  if (!name || name.length > 96) throw Error("Give your assistant a name up to 96 characters.")
  const checked = captureSeed(seed.changes, seed.held, seed.origin)
  if (!checked || Object.keys(checked.changes).length !== Object.keys(seed.changes).length)
    throw Error("Choose a change that isn’t protected.")
  const entry = fresh("agent")
  return { ...entry, id, title: name, setup: { ...entry.setup, seed: checked } }
}

export function testFrames(frames: Frame[], source: string) {
  const pos = frames.findIndex((f) => f.id === source)
  if (pos < 0) return []
  const from = frames[pos]
  // This is a proximity hint, never a subject or lighting classification.
  // Use catalog order to break ties, without opening any originals.
  return frames
    .map((frame, index) => ({
      frame,
      scene: Number(!!from.scene_id && frame.scene_id === from.scene_id),
      lens: Number(!!from.lens && from.lens === frame.lens),
      camera: Number(!!from.camera && from.camera === frame.camera),
      distance: Math.abs(index - pos),
      index,
    }))
    .filter(({ frame: f }) => f.id !== source && !!f.edited && !f.misfire && f.pick !== -1)
    .sort(
      (a, b) =>
        b.scene - a.scene ||
        b.lens - a.lens ||
        b.camera - a.camera ||
        a.distance - b.distance ||
        b.index - a.index,
    )
    .map(({ frame }) => frame)
}

// Dry renders report deltas to three decimal places. Compare in those
// units so a half-step caused by rounding isn't mistaken for clipping.
export function limitedTrial(requested: Record<string, number>, effective: Record<string, number>) {
  return Object.entries(requested).some(([key, value]) => {
    const difference = Math.round(Math.abs(value - (effective[key] ?? 0)) * 1000)
    return difference > (key === "Exposure2012" ? 5 : 500)
  })
}
