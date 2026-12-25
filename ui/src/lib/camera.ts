/** EXIF Model codes as the camera’s friendly name. Unknown codes stay as stored. */

const NAMES: Record<string, string> = {
  "ILCE-7M3": "Sony A7 III",
  "ILCE-7RM2": "Sony A7R II",
  "ILCE-7RM3": "Sony A7R III",
  "ILCE-7RM4": "Sony A7R IV",
  "ILCE-7RM5": "Sony A7R V",
  "ILCE-7M2": "Sony A7 II",
  "ILCE-7M4": "Sony A7 IV",
  "ILCE-7": "Sony A7",
  "ILCE-9": "Sony A9",
  "ILCE-1": "Sony A1",
}

export function friendlyCamera(model: string | null | undefined): string {
  const raw = (model || "").trim()
  if (!raw) return ""
  return NAMES[raw] || NAMES[raw.replace(/\s+/g, "")] || raw
}
