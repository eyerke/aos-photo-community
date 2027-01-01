export type KeyInput = {
  key: string
  code?: string
  meta?: boolean
  ctrl?: boolean
  alt?: boolean
  shift?: boolean
}

export type CullPlace = "grid" | "loupe" | "compare"

export type CullCommand =
  | { type: "pick" }
  | { type: "reject" }
  | { type: "unflag" }
  | { type: "rate"; stars: number }
  | { type: "label"; color: "Red" | "Yellow" | "Green" | "Blue" }
  | { type: "next" }
  | { type: "prev" }
  | { type: "next-group" }
  | { type: "prev-group" }
  | { type: "loupe" }
  | { type: "grid" }
  | { type: "zoom" }
  | { type: "zoom-by"; factor: number }
  | { type: "zoom-preset"; preset: "fit" | "fill" | "100" | "200" }
  | { type: "compare" }
  | { type: "pin" }
  | { type: "swap" }
  | { type: "survey" }
  | { type: "face-focus"; reverse?:boolean }
  | { type: "info" }
  | { type: "auto-advance" }
  | { type: "columns"; delta: number }

const COLORS = {
  "6": "Red",
  "7": "Yellow",
  "8": "Green",
  "9": "Blue",
} as const

/** Photo Mechanic style map. Cmd or Ctrl plus +/− zooms the grid or the loupe. */
export function cullCommand(input: KeyInput, place: CullPlace): CullCommand | null {
  const meta = Boolean(input.meta || input.ctrl)
  const alt = Boolean(input.alt)
  const key = input.key
  if (meta && alt) return null
  if (meta && (key === "=" || key === "+" || input.code === "Equal" || input.code === "NumpadAdd")) {
    return place === "grid" ? { type: "columns", delta: -1 } : { type: "zoom-by", factor: 1.25 }
  }
  if (meta && (key === "-" || key === "_" || input.code === "Minus" || input.code === "NumpadSubtract")) {
    return place === "grid" ? { type: "columns", delta: 1 } : { type: "zoom-by", factor: 0.8 }
  }
  if (meta || alt && key !== "ArrowRight" && key !== "ArrowLeft") return null
  if (alt && key === "ArrowRight") return { type: "next-group" }
  if (alt && key === "ArrowLeft") return { type: "prev-group" }
  if (key === "ArrowRight") return { type: "next" }
  if (key === "ArrowLeft") return { type: "prev" }
  if (key === "p" || key === "P") return { type: "pick" }
  if (key === "x" || key === "X") return { type: "reject" }
  if (key === "u" || key === "U") return { type: "unflag" }
  if (key === "z" || key === "Z") return { type: "zoom" }
  if (key === "g" || key === "G" || key === "Escape") return { type: "grid" }
  if (place==="compare" && !input.shift && key.toLowerCase()==="r") return { type: "pin" }
  if (place==="compare" && !input.shift && key.toLowerCase()==="s") return { type: "swap" }
  if (key === "c" || key === "C") return { type: "compare" }
  if (key === "f" || key === "F") return input.shift ? { type: "face-focus", reverse:true } : { type: "face-focus" }
  if (key === "n" || key === "N") return { type: "survey" }
  if (key === "i" || key === "I") return { type: "info" }
  if (key === "CapsLock") return { type: "auto-advance" }
  if (key === " " || key === "Enter" || key === "e" || key === "E") return { type: "loupe" }
  if (key >= "0" && key <= "5") return { type: "rate", stars: Number(key) }
  if (key in COLORS) return { type: "label", color: COLORS[key as keyof typeof COLORS] }
  return null
}
