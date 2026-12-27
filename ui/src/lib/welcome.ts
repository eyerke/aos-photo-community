import { api } from "./api.ts"

export const workflows = {
  weddings: ["Weddings", "True-to-Life Wedding", "true-to-life-wedding"],
  portraits: ["Portraits", "Warm Film", "warm-film"],
  commercial: ["Commercial", "Clean Editorial", "clean-editorial"],
  personal: ["Personal", "Natural", "natural"],
} as const
export type Genre = keyof typeof workflows
export function welcome(signal?: AbortSignal) {
  return api<{show:boolean;genre:Genre|null}>("/welcome", {cache:"no-store", signal})
}
export function presetFor(genre?: Genre | null) {
  return genre ? workflows[genre]?.[2] ?? "ey" : "ey"
}
export function remember(genre?: Genre | null) {
  return api("/welcome", { method:"PUT", body:JSON.stringify({genre}) })
}
