type Photo = { id: string; group_id: string | null; blink_patch?: unknown }

// Use only the visible pool so Compare always respects the current filters.
// Prefer a verified eye alternative, then the closest frame in this burst.
// Preserve forward browsing for ties, singletons and ungrouped shoots.
export function comparePartner<T extends Photo>(rows: readonly T[], index: number, alternate?: T) {
  const frame = rows[index]
  if (!frame) return
  if (frame.group_id) {
    if (!frame.blink_patch && alternate && alternate.id !== frame.id) {
      const visible = rows.find(item => item.id === alternate.id && item.group_id === frame.group_id)
      if (visible) return visible
    }
    for (let step = 1; step < rows.length; step++) {
      const next = rows[index + step], previous = rows[index - step]
      if (next?.group_id === frame.group_id) return next
      if (previous?.group_id === frame.group_id) return previous
    }
  }
  return rows[index + 1] ?? rows[index - 1]
}

// With a reference pinned, Option-arrow moves the other pane across bursts.
// A missing group denotes a standalone photo, never an all-shoot burst.
export function nextBurst<T extends Photo>(rows: readonly T[], index: number, delta: 1 | -1, pinned?: string) {
  const frame = rows[index]
  if (!frame) return
  for (let i = index + delta; i >= 0 && i < rows.length; i += delta) {
    const item = rows[i]
    if (item.id !== pinned && (!frame.group_id || item.group_id !== frame.group_id)) return item
  }
}
