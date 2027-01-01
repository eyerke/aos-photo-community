import { reusable, type Turn } from "./studioConversations.ts"
import type { Plan, Proof } from "./studioTools.ts"
import { spokenVersions, type Takes, type Recipe } from "./studioTakes.ts"
import { canRevise, displayedTake } from "./studioTakeView.ts"

export type SavedVersions = Takes & { against?: number; base: string; prints: string[]; held: string[] }
export type VersionChoice = { take?: number; against?: number }
export type Comparison = { take: number; against: number }

function equal(a: Recipe, b: Recipe) {
  return Object.keys(a).length === Object.keys(b).length && Object.entries(a).every(([k, v]) => b[k] === v)
}

// Store the choices available at this exact reply. Never infer a version from
// prose, transfer a pending ticket or treat a batch's example as its own edit.
export function saveVersions(proof?: Proof, plan?: Plan, against?: number): SavedVersions | undefined {
  if (
    !canRevise(proof, plan) ||
    !plan ||
    plan.borrowed ||
    plan.group ||
    (plan.scope && plan.scope !== "frame") ||
    proof.count !== 1 ||
    proof.total !== 1 ||
    proof.frames.length !== 1 ||
    proof.takes.length < 2 ||
    proof.takes.length > 8 ||
    proof.geometry ||
    proof.local ||
    proof.effect ||
    proof.restored ||
    proof.prints?.length !== proof.takes.length ||
    !proof.base ||
    ![proof.base, ...proof.prints].every((x) => /^[a-f0-9]{64}$/.test(x))
  )
    return
  const held = [...new Set(proof.preserve ?? [])]
  if (
    proof.takes.some((r) => !reusable(r) || held.some((k) => Object.hasOwn(r, k))) ||
    !equal(displayedTake(proof), proof.takes[proof.take - 1])
  )
    return
  return {
    take: proof.take,
    takes: proof.takes,
    base: proof.base,
    prints: proof.prints,
    held,
    ...(against && against !== proof.take && proof.takes[against - 1] ? { against } : {}),
  }
}

export function comparisonRequest(query: string): VersionChoice | undefined {
  const q = spokenVersions(
    query
      .trim()
      .toLowerCase()
      .replace(/[.?!]+$/, "")
      .replace(/^(?:(?:please|can you|could you) )+/, "")
      .replace(/\s+/g, " "),
  )
  const pair = q.match(
    /^(?:compare|show(?: me)?|see) (?:the )?(?:saved )?(?:versions?|previews?) #?(\d{1,2}) (?:and|with|to|against|vs\.?|versus) (?:version |preview )?#?(\d{1,2})(?: side by side)?$/,
  )
  if (pair) return { against: Number(pair[1]), take: Number(pair[2]) }
  if (
    /^(?:reopen|resume|bring back|show(?: me)?|compare|open|continue|review) (?:(?:my|the|our|those|these|this|last|previous|saved|edit|photo) )*(?:versions|comparison|variations)(?: again)?$/.test(
      q,
    )
  )
    return {}
  const single = q.match(
    /^(compare with|compare to|show(?: me)?|reopen|go back to|try|bring back|return to|use) (?:the )?(?:saved )?(?:version|preview) #?(\d{1,2})(?: again)?$/,
  )
  if (single)
    return single[1].startsWith("compare") ? { against: Number(single[2]) } : { take: Number(single[2]) }
}

export function chooseComparison(
  stack: Takes & { against?: number },
  choice: VersionChoice,
): Comparison | string {
  const take = choice.take ?? stack.take
  const against =
    choice.against ?? (take === stack.take ? (stack.against ?? (take === 1 ? 2 : take - 1)) : stack.take)
  const total = stack.takes.length
  if (total < 2) return "There’s only one preview here. Try a change first."
  if (![take, against].every((i) => Number.isInteger(i) && i > 0 && i <= total))
    return "Choose versions from 1 to " + total + "."
  if (take === against) return "Choose two different versions to compare."
  return { take, against }
}
export function latestVersions(turns: Turn[], frame?: string) {
  if (!frame) return
  for (let i = turns.length - 1; i >= 0; i--) {
    const turn = turns[i]
    if (turn.role === "studio" && turn.frame === frame && turn.versions) return { through: i + 1, turn }
  }
}

// Consecutive changes belong together only while the later reply still
// contains every earlier rendering. Keep the original transcript offsets
// for branching, even when earlier messages are paged out of the view.
export function comparisonRuns(turns: Turn[]) {
  const groups = new Map<number, number[]>()
  const folded = new Set<number>()
  for (let i = turns.length - 1; i >= 0; i--) {
    const current = turns[i]
    const stack = current.versions
    if (!current.frame || !stack || !current.changes) continue
    const indices = [i]
    let start = i
    while (start > 0) {
      if (turns[start - 1].role === "user" && turns[start - 1].frame === current.frame) start--
      const prev = turns[start - 1]
      if (!prev?.changes || prev.role !== "studio" || prev.frame !== current.frame || prev.selection) break
      if (prev.versions) {
        if (prev.versions.base !== stack.base || !prev.versions.prints.every((d, n) => stack.prints[n] === d))
          break
      } else if (!equal(prev.changes, stack.takes[0])) break
      indices.push(--start)
      if (!prev.versions) {
        if (turns[start - 1]?.role === "user" && turns[start - 1].frame === current.frame) start--
        break
      }
    }
    for (let n = start; n < i; n++) folded.add(n)
    groups.set(i, indices.reverse())
    i = start
  }
  return { groups, folded }
}
