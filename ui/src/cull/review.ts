import {useLocation} from "react-router-dom"
import type {Frame} from "../lib/api.ts"
import {frameV2Meta, type V2CullState} from "./selection.ts"

export const FILTERS = [
  { label: "All", id: "all" },
  { label: "Keeper", id: "keepers" },
  { label: "Maybe", id: "maybe" },
  { label: "Hero", id: "heroes" },
  { label: "Reject", id: "rejects" },
  { label: "Check eyes", id: "eyes" },
  { label: "Needs review", id: "review" },
] as const

export function checkEyes(frame: Frame) {
  return frame.pick !== -1 && (frame.eyes === "closed" || frame.eyes === "partial")
}

export type ReviewState = {
  shootId: string
  query: string
  filter: typeof FILTERS[number]["id"]
  v2Filter: "all" | V2CullState
  columns: number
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

export function matchingFrames(frames: Frame[], groupLookup: Map<string, Frame[]>,
  {query,filter,v2Filter,infantMode}: Pick<ReviewState, "query" | "filter" | "v2Filter" | "infantMode">) {
    const term = query.trim().toLowerCase()
    return frames.filter((frame) => {
      if (term && !frame.filename.toLowerCase().includes(term)) return false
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
