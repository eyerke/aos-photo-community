const minus = "−"

export function formatInt(value: number): string {
  return new Intl.NumberFormat("en-US").format(value)
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—"
  const date = new Date(value.includes("T") ? value : value.replace(" ", "T"))
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })
}

export function signed(value: number, digits: number, suffix = ""): string {
  const abs = Math.abs(value).toFixed(digits)
  if (value < 0) return `${minus}${abs}${suffix}`
  if (value > 0) return `+${abs}${suffix}`
  return `${abs}${suffix}`
}

export function formatEV(value: number): string {
  return signed(value, 2, " EV")
}

export function formatTemp(value: number): string {
  return `${formatInt(Math.round(value))} K`
}

export function formatSlider(name: string, value: number): string {
  if (name === "Exposure2012") return formatEV(value)
  if (name === "Temperature") return formatTemp(value)
  if (name === "Tint") return signed(value, 0)
  if (name === "CropAngle") return signed(value, 1, "°")
  return signed(value, 0)
}

export function formatBytes(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`
  const units = ["KB", "MB", "GB"]
  let n = bytes / 1000
  let i = 0
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000
    i += 1
  }
  return `${n.toFixed(1)} ${units[i]}`
}

export function formatPct(value: number): string {
  const abs = Math.abs(value).toFixed(1)
  return value < 0 ? `${minus}${abs}%` : `${abs}%`
}

export const STATUS_LABEL: Record<string, string> = {
  ingested: "Ingested",
  culled: "Culled",
  edited: "Edited",
  written: "Written",
  delivered: "Delivered",
  learned: "Learned",
}
