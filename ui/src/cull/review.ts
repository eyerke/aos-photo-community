import {useLocation} from "react-router-dom"
import {hasEyeWarning,uncertainEyes} from "./geometry.ts"
import type {Frame} from "../lib/api.ts"
import {frameV2Meta, type V2CullState} from "./selection.ts"

export const LABEL_COLOR: Record<string,string> = {
  Red:"#f08680", Yellow:"#eabe64", Green:"#6fc795", Blue:"#77aafb", Purple:"#be96f0",
}

export const FILTERS = [
  { label: "All", id: "all" },
  { label: "Flagged", id: "keepers" },
  { label: "Unflagged", id: "maybe" },
  { label: "Five stars", id: "heroes" },
  { label: "Rejected", id: "rejects" },
  { label: "Check eyes", id: "eyes" },
  { label: "Needs review", id: "review" },
] as const

export function checkEyes(frame: Frame) {
  return frame.pick !== -1 && hasEyeWarning(frame)
}

export type Refinement = {
  rating?: number
  exact?: boolean
  colors?: string[]
  issues?: string[]
  noBurstPick?: boolean
}

export function filterSummary(refine?: Refinement) {
  if (!refine) return ""
  const {rating,exact,colors,issues} = refine
  const stars = rating === undefined ? "" : rating === 0 ? "Unrated" : rating+"★"+(exact || rating===5 ? "" : "+")
  return [refine.noBurstPick ? "Bursts without a flag" : "",stars,colors?.map(color=>color==="None" ? "No label":color).join(" / "),issues?.join(" / ")].filter(Boolean).join(" · ")
}

function matchesRefinement(frame:Frame, {rating,exact,colors,issues}:Refinement) {
  const stars = frame.rating ?? 0
  if (rating !== undefined && (exact || rating===0 ? stars!==rating : stars<rating)) return false
  if (colors?.length && !colors.includes(frame.label || "None")) return false
  if (issues?.length && !issues.some(issue=>{
    if (issue==="Check eyes") return hasEyeWarning(frame)
    if (issue==="Uncertain eyes") return uncertainEyes(frame)
    if (issue==="Soft focus") return !!frame.blur
    if (issue==="Bright") return frame.exposure_badge==="overexposed"
    return issue==="Dark" && frame.exposure_badge==="underexposed"
  })) return false
  return true
}

export type ReviewState = {
  // An explicit Cull → Develop handoff freezes the visible IDs, even if an
  // individual rating changes while editing. Grid reopens the original filters.
  batch?: string[]
  workflow?: "picks" | "remaining"
  refine?: Refinement
  shootId: string
  query: string
  filter: typeof FILTERS[number]["id"]
  v2Filter: "all" | V2CullState
  columns?: number
  infantMode: boolean
  autoAdvance: boolean
}

export function useReviewState(shootId: string) {
  const saved = useLocation().state?.review as ReviewState | undefined
  return saved?.shootId === shootId ? saved : undefined
}

export function groupIndex(frames: Frame[]) {
  const map = new Map<string, Frame[]>()
  for (const frame of frames) {
    const key = frame.group_id || frame.id
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(frame)
  }
  return map
}

// Use the whole shoot. A keeper hidden by a filename or rating filter still counts.
export function unpickedBursts(groups: Map<string, Frame[]>) {
  const ids = new Set<string>()
  for (const [id, members] of groups) {
    if (members.length > 1 && !members.some(frame => frame.pick === 1)) ids.add(id)
  }
  return ids
}

export function matchingFrames(frames: Frame[], groupLookup: Map<string, Frame[]>,
  {query,filter,v2Filter,infantMode,refine,batch}: Pick<ReviewState, "batch" | "refine" | "query" | "filter" | "v2Filter" | "infantMode">,
  burstIds?: ReadonlySet<string>) {
    if (batch) {
      const ids = new Set(batch)
      return frames.filter(frame=>ids.has(frame.id))
    }
    const missing = refine?.noBurstPick ? burstIds ?? unpickedBursts(groupLookup) : null
    const term = query.trim().toLowerCase()
    return frames.filter((frame) => {
      if (missing && (!frame.group_id || !missing.has(frame.group_id))) return false
      if (term && !frame.filename.toLowerCase().includes(term)) return false
      if (refine && !matchesRefinement(frame,refine)) return false
      if (v2Filter !== "all") {
        const g = groupLookup.get(frame.group_id || frame.id) || [frame]
        if (frameV2Meta(frame, g, infantMode).state !== v2Filter) return false
      }
      if (filter === "keepers") return frame.pick === 1
      if (filter === "rejects") return frame.pick === -1
      if (filter === "maybe") return frame.pick !== 1 && frame.pick !== -1
      if (filter === "review") return frame.label === "Yellow"
      if (filter === "eyes") return checkEyes(frame)
      if (filter === "heroes") return frame.rating === 5
      return true
    })
}
