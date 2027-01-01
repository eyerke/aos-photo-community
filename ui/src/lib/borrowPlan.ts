import { lookPlan } from "./chatExamples.ts"
import { canMatch, protection } from "./studioBrief.ts"
import {
  borrowHolds,
  borrowTargets,
  lastMoves,
  sourceBrief,
  versions,
  type LookDraft,
  type LookPicker,
} from "./studioBorrow.ts"
import type { Frame, Plan } from "./studioTools.ts"
import type { Notebook } from "./useStudioConversations.ts"
import { versionMoves, versionRuns } from "./studioVersionMatch.ts"

// Resolve the selected source against the latest catalog. No chat settings,
// selection, transcript or write token from that source becomes the destination.
export async function borrowPlan(
  book: Notebook,
  shoot: string,
  frames: Frame[],
  picker: LookPicker,
  draft: LookDraft,
) {
  const data = await book.checkBrief(draft.versions)
  const row = data.items.find((x) => x.id === draft.id)
  const { comparison } = draft
  if (!row || (row.id === book.current.id && !comparison))
    throw Error("Choose another chat, assistant or project.")
  const context = sourceBrief(row, data.items)
  const layers = versions(context.layers)
  if (
    layers.length !== draft.versions.length ||
    layers.some((x, i) => x.id !== draft.versions[i].id || x.version !== draft.versions[i].version)
  )
    throw Error("The source changed. Refresh the saved looks.")
  const { target, group } = picker
  if (target.part !== "all" && draft.part !== target.part)
    throw Error("Keep the selected settings or start a new review.")
  let base = borrowHolds(target, book.context.preserve, context.preserve)
  let exclude: string | undefined
  let source: Plan
  let proofVersions: { take: number; takes: (Record<string, number> | null)[] } | undefined
  if (draft.recent || comparison) {
    if (row.kind !== "chat" || draft.index !== undefined || (comparison && draft.recent))
      throw Error("Choose a chat with a slider preview.")
    const opened = await book.open(row.id)
    if (opened.archived || opened.version !== row.version || opened.id !== row.id)
      throw Error("The saved preview changed. Refresh the saved looks.")
    if (comparison) {
      const run = versionRuns(opened.events).find((r) => r.through === comparison.through)
      if (!run) throw Error("That comparison changed. Refresh the saved looks.")
      base = protection([...base, ...run.stack.held])
      const locked = protection(base, draft.part)
      const changes = versionMoves(run, comparison.take, locked)
      if (!changes) throw Error("Choose a version with available changes.")
      if (group) {
        const takes = run.stack.takes.map((_, i) => versionMoves(run, i + 1, locked) ?? null)
        if (takes.filter(Boolean).length > 1) proofVersions = { take: comparison.take, takes }
      }
      exclude = run.frame
      source = { intent: "adjust", changes }
    } else {
      const previous = lastMoves(opened.events)
      if (!previous) throw Error("The saved preview changed. Refresh the saved looks.")
      source = { intent: "adjust", changes: previous.changes }
    }
  } else {
    if (draft.index === undefined && !context.profile && !Object.keys(context.changes).length)
      throw Error("Choose an example to match.")
    const index = draft.index ?? -1
    source = await lookPlan({ context, profiles: data.profiles }, shoot, target.ids[0], index, group)
  }
  const held = protection(base, draft.part)
  const ids = borrowTargets(target, frames, exclude ?? source.referenceFrame)
  if (comparison && (!ids.includes(comparison.sample) || !comparison.proof))
    throw Error("Check the example on your chosen photos first.")
  if (!group && (ids.length !== 1 || ids[0] !== target.ids[0]))
    throw Error("Return to the original photo to continue.")
  if (
    !canMatch(held, "all") ||
    (source.changes && Object.keys(source.changes).every((k) => held.includes(k)))
  )
    throw Error("These adjustments are protected. Choose another look.")
  const plan: Plan = {
    ...source,
    scope: group ? "group" : "frame",
    group: group ? ids : undefined,
    target: comparison?.sample ?? ids[0],
    exclude,
    matchPart: draft.part,
    preserve: base,
    // A same-chat preview appends its own reply. checkBrief still verifies
    // the current writer and linked instructions against the latest catalog.
    borrowed: {
      title: comparison ? row.title + " · Version " + comparison.take : row.title,
      layers: row.id === book.current.id ? undefined : layers,
    },
  }
  const label = comparison
    ? "Version " + comparison.take
    : draft.recent
      ? "Last slider preview"
      : draft.index !== undefined
        ? "Example " + (draft.index + 1)
        : (source.name ?? "Editing instructions")
  return { plan, ids, held, proofVersions, label: label + " from “" + row.title + "”" }
}
