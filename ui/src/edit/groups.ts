export const SYNC_GROUPS = [
  { id: "exposure_tone", label: "Exposure & Tone" },
  { id: "white_balance", label: "White Balance" },
  { id: "presence", label: "Presence" },
  { id: "tone_curve", label: "Tone Curve" },
  { id: "hsl", label: "HSL" },
  { id: "crop_straighten", label: "Crop & Straighten" },
  { id: "local_masks", label: "Local Masks" },
  { id: "heal", label: "Heal" },
] as const

export type SyncGroupId = (typeof SYNC_GROUPS)[number]["id"]

export function allGroups(on: boolean): Record<SyncGroupId, boolean> {
  return Object.fromEntries(SYNC_GROUPS.map((group) => [group.id, on])) as Record<SyncGroupId, boolean>
}

export function standardGroups():Record<SyncGroupId,boolean> {
  return {...allGroups(true),heal:false,crop_straighten:false,local_masks:false}
}

// Carry the creative adjustments across lighting changes, keeping the
// destination's basic tone, white balance and photo-specific corrections.
export function lookGroups(): Record<SyncGroupId,boolean> {
  return {...allGroups(false),presence:true,tone_curve:true,hsl:true}
}
