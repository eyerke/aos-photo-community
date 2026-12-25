import { useEffect, useState } from "react"
import { api } from "../lib/api.ts"
export type TouchFace = { index: number; bbox: number[]; detected?: boolean }

export type TouchRecipe = {
  acne: { enabled: boolean; amount: number }
  smooth: { enabled: boolean; amount: number }
  teeth: { enabled: boolean; amount: number }
  eyes: { enabled: boolean; amount: number }
  flyaways: { enabled: boolean; amount: number }
}

export const DEFAULT_RECIPE: TouchRecipe = {
  acne: { enabled: true, amount: 80 },
  smooth: { enabled: true, amount: 70 },
  teeth: { enabled: true, amount: 60 },
  eyes: { enabled: true, amount: 55 },
  flyaways: { enabled: true, amount: 75 },
}

export function usePortraitTouchUp(photoId: string | undefined) {
  const [recipe, setRecipe] = useState<TouchRecipe>(DEFAULT_RECIPE)
  const [faces, setFaces] = useState<TouchFace[]>([])
  const [face, setFace] = useState("all")
  const [rev, setRev] = useState(0)
  const [source, setSource] = useState(photoId)
  const [preparedFace, setPreparedFace] = useState<string>()
  const ready = !!photoId && preparedFace === face
  const [error, setError] = useState<string | null>(null)
  const [compare, setCompare] = useState(false)
  const [saving, setSaving] = useState(false)

  const loading = !!photoId && !ready && !error
  if (source !== photoId) {
    setSource(photoId)
    setRecipe(DEFAULT_RECIPE)
    setFace("all")
    setPreparedFace(undefined)
    setFaces([])
    setError(null)
  }

  useEffect(() => {
    if (!photoId) return
    let cancelled = false
    void api<{ faces?: TouchFace[] }>(`/photos/${photoId}/retouch/prepare`, {
      method: "POST",
      body: JSON.stringify({ face }),
    })
      .then((body) => {
        if (cancelled) return
        setFaces(body.faces || [])
        setRev((value) => value + 1)
        setPreparedFace(face)
        setError(null)
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message)
      })

    return () => {
      cancelled = true
    }
  }, [photoId, face])

  useEffect(() => {
    if (!photoId) return
    function down(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) return
      if (event.key === "\\" || event.code === "Space") {
        event.preventDefault()
        setCompare(true)
      }
    }
    function up(event: KeyboardEvent) {
      if (event.key === "\\" || event.code === "Space") setCompare(false)
    }
    function blur() {
      setCompare(false)
    }
    window.addEventListener("keydown", down)
    window.addEventListener("keyup", up)
    window.addEventListener("blur", blur)
    return () => {
      window.removeEventListener("keydown", down)
      window.removeEventListener("keyup", up)
      window.removeEventListener("blur", blur)
      setCompare(false)
    }
  }, [photoId])

  function patch(key: keyof TouchRecipe, next: Partial<TouchRecipe[keyof TouchRecipe]>) {
    setRecipe((current) => ({ ...current, [key]: { ...current[key], ...next } }))
  }

  function resetAll() {
    setRecipe(DEFAULT_RECIPE)
  }

  return {
    recipe,
    setRecipe,
    faces,
    face,
    setFace,
    rev,
    ready,
    loading,
    error,
    compare,
    setCompare,
    saving,
    setSaving,
    patch,
    resetAll,
  }
}
