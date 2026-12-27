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
let lastReview: { shootId: string; frameId: string; review: unknown } | undefined

export function readPlace(): (Place & { review?: unknown }) | undefined {
  try {
    const place = JSON.parse(readPreference("aos-library-place") || "null")
    if (place && typeof place.shootId === "string" && typeof place.frameId === "string" &&
      (place.mode === "edit" || place.mode === "loupe") && Number.isInteger(place.position) && place.position > 0) {
      const review = lastReview?.shootId === place.shootId && lastReview?.frameId === place.frameId ? lastReview?.review : undefined
      return { ...place, review }
    }
  } catch { /* Ignore invalid preferences. */ }
}

// Only remember a photo once it is present in the loaded shoot. No paths or filenames.
export function useLibraryPlace(shootId: string, frameId: string | undefined, mode: Place["mode"], index: number, review?: unknown) {
  useLayoutEffect(() => {
    if (!shootId || !frameId) return
    // Switching from Loupe to Edit can finish before the editor reloads the shoot.
    // Reuse only a position already verified for the same photo.
    const previous = index < 0 ? readPlace() : undefined
    const position = previous?.shootId === shootId && previous.frameId === frameId ? previous.position : index + 1
    if (position > 0) {
      lastReview = review ? {shootId, frameId, review} : undefined
      storePreference("aos-library-place", JSON.stringify({shootId, frameId, mode, position}))
    }
  }, [shootId, frameId, mode, index, review])
}

export function previewKey(event:KeyboardEvent<HTMLAnchorElement>,open:()=>void){
  if(event.key!==" " || event.ctrlKey || event.altKey || event.metaKey || event.nativeEvent.isComposing)return
  event.preventDefault()
  if(!event.repeat)open()
}
