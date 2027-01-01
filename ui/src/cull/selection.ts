import { useEffect, useState } from "react"
import { eyeLabel, hasEyeWarning } from "./geometry.ts"
import type { Frame } from "../lib/api.ts"
export type V2CullState = "picked" | "extra" | "mine" | "look" | "not" | "rej"

export const V2_STATE_META: Record<
  V2CullState,
  { label: string; dotColor: string; opacity: number; hollow: boolean; textColor: string }
> = {
  picked: { label: "Top in group", dotColor: "#3E9B78", opacity: 1, hollow: false, textColor: "#58A8A8" },
  extra: { label: "Also flagged", dotColor: "#A1A1AA", opacity: 1, hollow: true, textColor: "#A1A1AA" },
  mine: { label: "Flagged by you", dotColor: "#58A8A8", opacity: 1, hollow: false, textColor: "#58A8A8" },
  look: { label: "Needs a look", dotColor: "#D8A24A", opacity: 1, hollow: false, textColor: "#D8A24A" },
  not: { label: "Set aside", dotColor: "#71717A", opacity: 0.55, hollow: false, textColor: "#A1A1AA" },
  rej: { label: "Rejected", dotColor: "#C85A53", opacity: 0.55, hollow: false, textColor: "#C85A53" },
}

// Ranking describes the group. A single photo has no runner-up.
export function reviewLabel(meta: {state:V2CullState; groupSize:number}) {
  return meta.state==="picked" && meta.groupSize===1 ? "Flagged" : V2_STATE_META[meta.state].label
}

// A rating or color also locks the frame. Only a flag changes pick attribution.
export function manualPick(frame:Frame) {
  return !!frame.locked_manual && frame.user_pick != null && frame.user_pick===frame.pick
}

export function decisionSummary(frame: Frame) {
  const notes = (frame.reasons || []).filter(note => {
    if (frame.pick !== 1 && note.startsWith("Kept")) return false
    if (frame.pick === 1 && /^(Rejected|Alternate)/.test(note)) return false
    return true
  })
  if (manualPick(frame)) return frame.pick === 1 ? "Manual flag" : frame.pick === -1 ? "Manual rejection" : "Manual decision"
  // Older catalogs keep the original wording in their AI explanations.
  return notes.map(note=>note.replace(/^Your pick\./, "Flagged by you.")).join(" · ") || (frame.pick === 1 ? "Flagged" : frame.pick === -1 ? "Rejected" : "Unflagged")
}

// The group index is rebuilt when the shoot changes. Reuse one ranking per
// group across counts, filtering and virtual rows, independent of visibility.
const ranks = new WeakMap<Frame[], Map<string, number>>()
function rankInGroup(group:Frame[], id:string) {
  if (group.length < 2) return 0
  let index = ranks.get(group)
  if (!index) {
    const sorted = [...group].sort((a,b)=>(b.cull_score ?? -Infinity) - (a.cull_score ?? -Infinity))
    index = new Map(sorted.map((frame,i)=>[frame.id,i]))
    ranks.set(group,index)
  }
  return index.get(id) ?? 0
}

export function frameV2Meta(
  frame: Frame,
  groupFrames: Frame[],
  infantMode = false,
): {
  state: V2CullState
  rankLabel: string
  rankIndex: number
  groupSize: number
  reasonChip: string
  positiveReason: boolean
} {
  const idx = rankInGroup(groupFrames,frame.id)
  const groupSize = Math.max(1,groupFrames.length)
  const rankLabel = infantMode ? "Review" : groupSize === 1 ? "Solo" : `${idx + 1} of ${groupSize}`

  if (infantMode && !manualPick(frame)) {
    return {
      state: "look",
      rankLabel: "Review",
      rankIndex: idx + 1,
      groupSize,
      reasonChip: "Your call",
      positiveReason: false,
    }
  }

  let state: V2CullState = "not"
  if (manualPick(frame) && frame.pick === 1) state = "mine"
  else if (frame.pick === 1 && idx === 0) state = "picked"
  else if (frame.pick === 1) state = "extra"
  else if (frame.pick === -1 && (manualPick(frame) || frame.duplicate_of || frame.misfire)) state = "rej"
  else if (frame.label === "Yellow" || frame.eyes === "partial") state = "look"
  else if (frame.pick === -1 && (frame.eyes === "closed" || frame.blur)) state = "rej"
  else if (frame.pick === -1) state = "not"
  else state = "look"

  let reasonChip = "Set aside"
  let positiveReason = frame.pick === 1
  if (manualPick(frame)) reasonChip = frame.pick === 1 ? "Flagged by you" : frame.pick === -1 ? "Rejected by you" : "Locked"
  else if (frame.duplicate_of) reasonChip = "Duplicate"
  else if (frame.misfire) reasonChip = "Misfire"
  else if (frame.eyes === "closed") reasonChip = "Eyes closed"
  else if (frame.blur) reasonChip = "Soft focus"
  else if (hasEyeWarning(frame)) reasonChip = "Check eyes"
  else if (frame.exposure_badge === "overexposed") reasonChip = "Bright exposure"
  else if (frame.exposure_badge === "underexposed") reasonChip = "Dark exposure"
  else if (frame.pick === 1 && frame.eyes === "open") {
    reasonChip = eyeLabel(frame)
    positiveReason = reasonChip === "Eyes open"
  }
  else if (frame.pick === 1) reasonChip = groupSize > 1 && idx === 0 ? "Top in group" : "Flagged"
  else if (state === "look") reasonChip = groupSize > 1 ? "Alternate" : "Review"
  if (!manualPick(frame) && (frame.blur || hasEyeWarning(frame) ||
      frame.exposure_badge === "overexposed" || frame.exposure_badge === "underexposed")) positiveReason = false

  return { state, rankLabel, rankIndex: idx + 1, groupSize, reasonChip, positiveReason }
}

export function useCullSelection(shootId: string) {
  const key = `aos-select:${shootId}`
  const [selected, setSelected] = useState<string[]>(() => {
    try {
      const raw = sessionStorage.getItem(key)
      const parsed = raw ? (JSON.parse(raw) as unknown) : []
      return Array.isArray(parsed) ? parsed.filter((item) => typeof item === "string") : []
    } catch {
      return []
    }
  })
  useEffect(() => {
    try { sessionStorage.setItem(key, JSON.stringify(selected)) } catch { /* Keep the in-memory selection when storage is unavailable. */ }
  }, [key, selected])
  return [selected, setSelected] as const
}

export function mergeDecisions(current:Frame[], changes:Frame[]) {
  const updates = new Map(changes.map(item=>[item.id,item]))
  return current.map(frame=>updates.get(frame.id) ?? frame)
}
