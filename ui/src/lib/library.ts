import { useLayoutEffect, type KeyboardEvent } from "react"

type Place = { shootId: string; frameId: string; mode: "loupe" | "edit"; position: number }

export function readPreference(key: string) {
  try { return localStorage.getItem(key) } catch { return null }
}

export function storePreference(key: string, value: string) {
  try { localStorage.setItem(key, value) } catch { /* The current view still works without storage. */ }
}

export function readPins(): Set<string> {
  try {
    const ids = JSON.parse(readPreference("aos-library-pins") || "[]")
    if (Array.isArray(ids)) return new Set(ids.filter(id => typeof id === "string"))
  } catch { /* Ignore invalid preferences. */ }
  return new Set()
}

// Review filters may contain search terms. Keep them in memory for this session.
type Progress = {position:number; total:number; picks:boolean}
let lastReview: { shootId: string; frameId: string; review: unknown; progress?:Progress } | undefined

export function readPlace(): (Place & { review?: unknown; progress?:Progress }) | undefined {
  try {
    const place = JSON.parse(readPreference("aos-library-place") || "null")
    if (place && typeof place.shootId === "string" && typeof place.frameId === "string" &&
      (place.mode === "edit" || place.mode === "loupe") && Number.isInteger(place.position) && place.position > 0) {
      const current = lastReview?.shootId === place.shootId && lastReview?.frameId === place.frameId ? lastReview : undefined
      return { ...place, review:current?.review, progress:current?.progress }
    }
  } catch { /* Ignore invalid preferences. */ }
}

// Only remember a photo once it is present in the loaded shoot. No paths or filenames.
export function useLibraryPlace(shootId: string, frameId: string | undefined, mode: Place["mode"], index: number, review?: unknown, queueIndex = -1, total = 0, picks = false) {
  useLayoutEffect(() => {
    if (!shootId || !frameId) return
    // Switching from Loupe to Edit can finish before the editor reloads the shoot.
    // Reuse only a position already verified for the same photo.
    const previous = index < 0 ? readPlace() : undefined
    const position = previous?.shootId === shootId && previous.frameId === frameId ? previous.position : index + 1
    if (position > 0) {
      const progress = queueIndex>=0 && total>queueIndex ? {position:queueIndex+1,total,picks} : previous?.progress
      lastReview = review ? {shootId, frameId, review, progress} : undefined
      storePreference("aos-library-place", JSON.stringify({shootId, frameId, mode, position}))
    }
  }, [shootId, frameId, mode, index, review, queueIndex, total, picks])
}

export function previewKey(event:KeyboardEvent<HTMLAnchorElement>,open:()=>void){
  if(event.key!==" " || event.ctrlKey || event.altKey || event.metaKey || event.nativeEvent.isComposing)return
  event.preventDefault()
  if(!event.repeat)open()
}
