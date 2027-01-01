import type { Shoot } from "./api.ts"
import { lightingChecks, type LightingGroup, type LightingPhoto } from "./lightingReview.ts"

export type WorkflowFrame = LightingPhoto & {
  key: string
  filename: string
  picked: boolean
  group: string
  reasons: string[]
}
export type WorkflowDetail = { frames: WorkflowFrame[]; profile: string | null }
export type ReviewItem = WorkflowFrame & { reviewId: string; issue: string; reference?: WorkflowFrame }

export function hasEdits(shoot: Shoot) {
  return shoot.edited_count == null
    ? ["edited", "written", "delivered", "learned"].includes(shoot.status)
    : shoot.edited_count > 0
}

export function destination(shoot: Shoot) {
  return "/shoots/" + shoot.id + (hasEdits(shoot) ? "/edit?review=1" : "/cull")
}

// Only compare settings inside a burst or scene. A setting difference is a
// prompt to look, not an assessment of exposure or a vote on the photograph.
export function reviewPlan(detail: WorkflowDetail, picks: number) {
  const groups = new Map<string, LightingGroup>()
  const byId = new Map<string, WorkflowFrame>()
  for (const f of detail.frames) {
    byId.set(f.id, f)
    if (f.group === "ungrouped") continue
    let group = groups.get(f.group)
    if (!group) {
      group = { id: f.group, kind: "sequence", count: 0, frames: [] }
      groups.set(f.group, group)
    }
    group.frames.push(f)
    group.count++
  }
  const flags = new Set(detail.frames.filter(f => f.reasons.length).map(f => f.id))
  // A blink is a poor reference, but it says nothing about the photographer's style.
  const differences = new Map(lightingChecks([...groups.values()], new Set(), flags).map(c => [c.frame, c]))
  // With a partial edit, never substitute unrelated images for missing picks.
  const selected = detail.frames.filter(f => !picks || f.picked)
  const checks: ReviewItem[] = []
  for (const f of selected) {
    const diff = differences.get(f.id)
    const issue = [...f.reasons, diff?.reason].filter(Boolean).join(" ")
    if (!issue) continue
    const reference = diff ? byId.get(diff.reference) : undefined
    checks.push({ ...f, issue, reference, reviewId: JSON.stringify([f.key, reference?.key, issue]) })
  }
  return { selected, checks }
}
