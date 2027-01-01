import type { Prediction } from "../lib/api.ts"
export type HealSpot = {
  id: string
  x: number
  y: number
  r: number
  feather: number
  sx: number | null
  sy: number | null
}

export type CropRecipe = {
  aspect: string
  portrait: boolean
  angle: number
  constrain?: boolean
  rotation: number
  flip_h: boolean
  flip_v: boolean
  crop: { left: number; top: number; right: number; bottom: number } | null
  spots: HealSpot[]
  user?: boolean
}

export function turn(rotation: number, delta: number) {
  return (((rotation + delta) % 360) + 360) % 360
}

export const ASPECTS: { id: string; label: string; testId: string }[] = [
  { id: "original", label: "Original", testId: "aspect-original" },
  { id: "free", label: "Free", testId: "aspect-free" },
  { id: "3:2", label: "3:2", testId: "aspect-3-2" },
  { id: "1:1", label: "1:1", testId: "aspect-1-1" },
  { id: "4:5", label: "4:5", testId: "aspect-4-5" },
  { id: "5:7", label: "5:7", testId: "aspect-5-7" },
  { id: "2:3", label: "2:3", testId: "aspect-2-3" },
  { id: "16:9", label: "16:9", testId: "aspect-16-9" },
]

const ASPECT_RATIO: Record<string, [number, number] | null> = {
  original: null,
  free: null,
  "1:1": [1, 1],
  "4:5": [4, 5],
  "5:7": [5, 7],
  "2:3": [2, 3],
  "3:2": [3, 2],
  "16:9": [16, 9],
}

export type CropBox = { left: number; top: number; right: number; bottom: number }

export function cropAspect(recipe: CropRecipe) {
  const ratio = ASPECT_RATIO[recipe.aspect]
  if (!ratio) return null
  return recipe.portrait ? ratio[1] / ratio[0] : ratio[0] / ratio[1]
}

export function cropBoxOf(recipe: CropRecipe, width: number, height: number): CropBox {
  const w = Math.max(1, width)
  const h = Math.max(1, height)
  if (recipe.aspect === "free" && recipe.crop) {
    return {
      left: clamp(recipe.crop.left, 0, 1),
      top: clamp(recipe.crop.top, 0, 1),
      right: clamp(recipe.crop.right, 0, 1),
      bottom: clamp(recipe.crop.bottom, 0, 1),
    }
  }
  const target = cropAspect(recipe)
  if (!target) return { left: 0, top: 0, right: 1, bottom: 1 }
  const current = w / h
  if (current > target) {
    const cropW = target / current
    const left = (1 - cropW) / 2
    return { left, top: 0, right: left + cropW, bottom: 1 }
  }
  const cropH = current / target
  const top = (1 - cropH) / 2
  return { left: 0, top, right: 1, bottom: top + cropH }
}

export function emptyRecipe(): CropRecipe {
  return {
    aspect: "original",
    portrait: false,
    angle: 0,
    rotation: 0,
    flip_h: false,
    flip_v: false,
    crop: null,
    spots: [],
  }
}

// Face detections use coordinates from the uncropped capture.
export function preservesFacePositions(recipe: CropRecipe) {
  return !recipe.crop && !recipe.angle && !recipe.rotation && !recipe.flip_h && !recipe.flip_v && recipe.aspect==="original"
}

export function recipeFrom(raw: Prediction["crop"]): CropRecipe {
  const base = emptyRecipe()
  if (!raw || typeof raw !== "object") return base
  const aspect = ASPECTS.some((item) => item.id === raw.aspect) ? String(raw.aspect) : "original"
  const rotation = [0, 90, 180, 270].includes(Number(raw.rotation)) ? Number(raw.rotation) : 0
  const crop = raw.crop
  const box =
    crop && crop.right - crop.left > 0.01 && crop.bottom - crop.top > 0.01
      ? {
          left: clamp(crop.left, 0, 1),
          top: clamp(crop.top, 0, 1),
          right: clamp(crop.right, 0, 1),
          bottom: clamp(crop.bottom, 0, 1),
        }
      : null
  const spots = (raw.spots || []).map((spot, index) => ({
    id: String(spot.id || index + 1),
    x: clamp(spot.x, 0, 1),
    y: clamp(spot.y, 0, 1),
    r: clamp(spot.r, 0.004, 0.25),
    feather: clamp(spot.feather, 0, 1),
    sx: spot.sx == null ? null : clamp(spot.sx, 0, 1),
    sy: spot.sy == null ? null : clamp(spot.sy, 0, 1),
  }))
  return {
    aspect,
    portrait: Boolean(raw.portrait),
    constrain: raw.constrain === true,
    angle: clamp(Number(raw.angle) || 0, -45, 45),
    rotation,
    flip_h: Boolean(raw.flip_h),
    flip_v: Boolean(raw.flip_v),
    crop: box,
    spots,
    user: Boolean(raw.user),
  }
}

export function clamp(value: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, value))
}
