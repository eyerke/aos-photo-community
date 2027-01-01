import { interpret, type Example, type Turn } from "./studioConversations.ts"
import { protection, type Part } from "./studioBrief.ts"
import type { Frame, Plan } from "./studioTools.ts"
import type { Scene } from "./studioScenes.ts"

// History can remember membership and restrictions. It cannot supply an edit,
// an approval, a source path or an executable plan.
export type SavedPhotos = { ids: string[]; count: number; part: Part; held: string[] }
export type SavedChoice =
  | { kind: "brief"; index: number }
  | { kind: "photo"; image: string }
  | { kind: "photo"; referenceFrame: string }
  | { kind: "photo"; referenceId: string }
  | { kind: "adjust"; changes: Record<string, number>; label: string; preserve: string[] }

export type Returning = {
  original: SavedPhotos
  scene: Scene
  unavailable: number
  choice?: SavedChoice
  exclude?: string
  issue?: string
}

export function chooseStyle(
  state: Returning,
  choice: SavedChoice | undefined,
  examples: Example[],
): Returning {
  const example = choice?.kind === "brief" ? examples[choice.index] : undefined
  const exclude =
    choice?.kind === "photo" && "referenceFrame" in choice
      ? choice.referenceFrame
      : example?.kind === "frame"
        ? example.id
        : undefined
  return { ...state, choice, exclude, issue: undefined }
}

export function currentSet(state: Returning) {
  const { scene, exclude, original, choice } = state
  const held = choice?.kind === "adjust" ? [...original.held, ...choice.preserve] : original.held
  return bookmark(
    scene.picked.filter((id) => id !== exclude),
    original.part,
    held,
  )
}

export function canSaveGroup(plan?: Plan) {
  return (
    !!plan &&
    plan.intent === "adjust" &&
    plan.scope === "group" &&
    !plan.sourceScope &&
    !plan.id &&
    !plan.afterExport &&
    !plan.storyVersion
  )
}

export function bookmark(ids: string[], part: Part = "all", held: string[] = []): SavedPhotos | undefined {
  if (!ids.length || ids.length > 1000 || new Set(ids).size !== ids.length) return
  return { ids: [...ids], count: ids.length, part, held: [...new Set(held)] }
}

export function lastBookmark(turns: Turn[]) {
  for (let i = turns.length - 1; i >= 0; i--) {
    const turn = turns[i]
    if (turn.role === "studio" && turn.selection) return turn.selection
  }
}

export function resumeQuery(query: string) {
  return /^(?:please )?(?:show|reopen|resume|restore|review|bring back|continue with|return to|open)(?: me)? (?:my |the |those |that )?(?:last |saved |previous |same )?(?:photo )?(?:selection|set|group|selected photos|chosen photos|photos I chose|photos I selected)[.!?]?$/i.test(
    query.trim(),
  )
}

export function availablePhotos(saved: SavedPhotos, frames: Frame[]) {
  const ready = new Map(frames.filter((f) => f.pick !== -1 && !f.misfire && !!f.edited).map((f) => [f.id, f]))
  return saved.ids.flatMap((id) => ready.get(id) ?? [])
}

export function resumePhotos(original: SavedPhotos, frames: Frame[]): Returning {
  const eligible = availablePhotos(original, frames).map((f) => f.id)
  return {
    original,
    unavailable: original.count - eligible.length,
    scene: {
      eligible,
      picked: [...eligible],
      tab: "matches",
      matches: eligible.map((id) => ({ id, role: "Saved photo" })),
    },
  }
}

export function exactSet(state: Returning, frames: Frame[], exclude = state.exclude) {
  const available = new Set(availablePhotos(state.original, frames).map((f) => f.id))
  const { picked } = state.scene
  if (
    new Set(picked).size !== picked.length ||
    picked.some((id) => !available.has(id) || !state.scene.eligible.includes(id))
  )
    throw Error("A chosen photo is no longer available. Reopen the saved selection.")
  const ids = picked.filter((id) => id !== exclude)
  if (!ids.length) throw Error("Choose at least one photo other than the reference.")
  return ids
}

export function savedChoice(query: string): SavedChoice | undefined {
  const q = query
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ")
    .replace(/[.!?]+$/, "")
    .replace(/^please /, "")
    .replace(
      / (?:on|to|for) (?:these|them|those|the selection|my selection|the saved selection|the chosen photos|the selected photos|this set|these photos|those photos)$/,
      "",
    )
  const ref = q.match(
    /^(?:(?:match|try|use|preview) )?(?:my |the )?(?:example|reference)(?: photo)? #?([1-9]\d?)$/,
  )
  if (ref) return { kind: "brief", index: Number(ref[1]) - 1 }
  if (
    /^(?:use|match|try|preview) (?:my |the |this )?(?:(?:chat|project|assistant) )?(?:look|style|profile|instructions)$/.test(
      q,
    )
  )
    return { kind: "brief", index: -1 }
  const text = q.replace(
    /^make (?:these|those|them|the selection|the chosen photos|the selected photos)(?: photos)? /,
    "",
  )
  const parsed = interpret(text.replace(/^(?:a little|a bit) /, "slightly "))
  if (
    parsed.notes.length ||
    parsed.blocked.length ||
    parsed.histogram !== undefined ||
    !Object.keys(parsed.changes).length
  )
    return
  return { kind: "adjust", changes: parsed.changes, label: query.slice(0, 120), preserve: parsed.preserve }
}

export function restrictions(saved: SavedPhotos, current: string[], choice?: SavedChoice) {
  return protection(
    [...saved.held, ...current, ...(choice?.kind === "adjust" ? choice.preserve : [])],
    saved.part,
  )
}
