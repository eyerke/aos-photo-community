export type ShortcutRow = {
  group: "Cull" | "Edit" | "View" | "Review"
  keys: string
  action: string
  bound: string
}

/** Darkroom map. `bound` is where the key actually runs. */
export const SHORTCUTS: ShortcutRow[] = [
  { group: "Review", keys: "A / N / S", action: "Approve untouched / Needs work / Skip", bound: "Portrait review" },
  { group: "Review", keys: "⌘Z", action: "Undo a review decision", bound: "Portrait review" },
  { group: "Review", keys: "J", action: "Jump by photo name or number", bound: "Portrait review" },
  { group: "Review", keys: "C", action: "Compare RAW and edited", bound: "Portrait review" },
  { group: "Review", keys: "\\", action: "Hold to see the RAW", bound: "Portrait review" },
  { group: "Review", keys: "← →", action: "Previous / next match", bound: "Portrait review" },
  { group: "Cull", keys: "V", action: "Hold to compare expressions", bound: "Loupe, within a burst" },
  { group: "Cull", keys: "B", action: "Use photo as shoot cover", bound: "Grid, Loupe and Edit" },
  { group: "Cull", keys: "⌘A / ⌘D", action: "Select / clear visible photos", bound: "Grid" },
  { group: "Cull", keys: "P", action: "Pick / Keeper", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "X", action: "Reject", bound: "Cull, loupe, and edit except Crop" },
  { group: "Cull", keys: "U", action: "Unflag", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "1–5", action: "Star rating", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "0", action: "Clear rating", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "6 / 7 / 8 / 9", action: "Label red / yellow / green / blue", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "← →", action: "Previous / next photo", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "↑ ↓ / PgUp PgDn", action: "Move by row or page", bound: "Grid" },
  { group: "Cull", keys: "Home / End", action: "First / last in row. Add ⌘ for entire grid", bound: "Grid" },
  { group: "Cull", keys: "F2", action: "Focus ratings. Use ← → and Esc to return", bound: "Grid tile" },
  { group: "Cull", keys: "Enter / Esc", action: "Expand / collapse a burst", bound: "Stacked grid" },
  { group: "Cull", keys: "⌥← ⌥→", action: "Previous / next group", bound: "Cull and loupe" },
  { group: "Cull", keys: "⌘Z", action: "Undo last decision", bound: "Cull and loupe" },
  { group: "Cull", keys: "Caps Lock", action: "Auto-advance", bound: "Cull and loupe" },
  { group: "Cull", keys: "E / Space", action: "Loupe. Space holds blink original.", bound: "Cull and loupe" },
  { group: "Cull", keys: "Shift+S", action: "Swap open-eye alternate", bound: "Cull and loupe" },
  { group: "Cull", keys: "M", action: "Outline the patched region", bound: "Loupe, when a blink fix is showing" },
  { group: "View", keys: "⌘K", action: "Search shoots and photos", bound: "Workspace" },
  { group: "View", keys: "G or Esc", action: "Grid", bound: "Loupe and compare" },
  { group: "View", keys: "E", action: "Loupe", bound: "Cull" },
  { group: "View", keys: "D", action: "Edit / Develop", bound: "Cull and loupe" },
  { group: "View", keys: "C", action: "2-up Compare", bound: "Cull, loupe, and edit" },
  { group: "View", keys: "R", action: "Pin or unpin the active photo", bound: "Two-photo Compare · use ← → to change the other photo" },
  { group: "View", keys: "⇧J", action: "Choose a reference photo", bound: "Edit" },
  { group: "View", keys: "K", action: "Toggle clipping warnings", bound: "Edited photo" },
  { group: "View", keys: "J", action: "Jump by filename or number", bound: "Loupe, pinned Compare and Edit" },
  { group: "View", keys: "Z", action: "100% zoom toggle, drag to pan", bound: "Loupe, Compare, Survey and Edit" },
  { group: "View", keys: "⌥ Drag", action: "Align one photo independently", bound: "Zoomed Compare · Fit resets alignment" },
  { group: "View", keys: "F / ⇧ F", action: "Next or previous face", bound: "Loupe or Compare · Esc fits photo" },
  { group: "View", keys: "F", action: "Inspect faces", bound: "Grid, Survey or Edit" },
  { group: "View", keys: "N", action: "Survey", bound: "Cull and loupe" },
  { group: "View", keys: "I", action: "Info overlay", bound: "Cull and loupe" },
  { group: "View", keys: "Shift+Tab", action: "Cinema / Lights-Out", bound: "Anywhere" },
  { group: "View", keys: "?", action: "Keyboard shortcuts", bound: "Anywhere" },
  { group: "Cull", keys: "⌘+ / ⌘−", action: "Bigger or smaller thumbnails", bound: "Cull" },
  { group: "Cull", keys: "⌘1 / ⌘2 / ⌘3", action: "All / Keeper / Reject", bound: "Cull" },
  { group: "Edit", keys: "Shift+R", action: "Pin or hide review bar", bound: "Edit" },
  { group: "Edit", keys: "H", action: "Toggle favorite for style training", bound: "Edit" },
  { group: "Edit", keys: "R", action: "Crop and straighten", bound: "Edit" },
  { group: "Edit", keys: "X", action: "Portrait or landscape crop", bound: "Edit, crop tool" },
  { group: "Edit", keys: "Q", action: "Spot heal", bound: "Edit" },
  { group: "Edit", keys: "\\", action: "Hold for raw Before", bound: "Edit" },
  { group: "Edit", keys: "⌥ Click", action: "Focus one section or show all", bound: "Adjustment headings" },
  { group: "Edit", keys: "⌘⇧C", action: "Copy adjustments", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧V", action: "Paste adjustments", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧S", action: "Sync the selection", bound: "Edit" },
  { group: "Edit", keys: "⌘Z", action: "Undo edit slider", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧Z", action: "Redo edit slider", bound: "Edit" },
  { group: "Edit", keys: "L", action: "Lock the active slider", bound: "Not bound" },
  { group: "Edit", keys: "⌥⌘Z", action: "Undo automatic culling", bound: "Cull" },
  { group: "Edit", keys: "⌘⇧C", action: "Run cull", bound: "Cull" },
  { group: "Edit", keys: "⌘⇧E", action: "Run edit", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧W", action: "Write", bound: "Edit" },
  { group: "Edit", keys: "⌘A / ⌘D", action: "Select all / none", bound: "Edit" },
  { group: "View", keys: "⌘⌥L", action: "Show library", bound: "Anywhere" },
  { group: "View", keys: "⌘I", action: "Import photos", bound: "Anywhere" },
  { group: "Edit", keys: "⌘,", action: "Settings", bound: "Anywhere" },
]

export function emitShortcut(name: string) {
  window.dispatchEvent(new CustomEvent("aos-shortcut", { detail: name }))
}

export function typingTarget(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable) return true
  return Boolean(target.closest("[role='slider'], [role='dialog'], [contenteditable='true']"))
}

/** Standard macOS accelerators the webview must leave for the native menu. */
export function nativeAccelerator(event: KeyboardEvent) {
  const meta = event.metaKey || event.ctrlKey
  if (!meta) return false
  const key = event.key.toLowerCase()
  if (event.ctrlKey && event.metaKey && key === "f") return true
  if (event.altKey || event.shiftKey) return false
  return key === "c" || key === "v" || key === "x" || key === "q" || key === "m" || key === "w"
}
