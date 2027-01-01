// Every extra belongs to the original flag, even if another photo replaces it.
// Persist only the reviewed changes. The engine verifies membership and total.
export type BurstChoice = { replacement?: string; extras: string[] }
export type BurstChoices = Record<string, BurstChoice>
export type ChoiceIntent = "current" | "switch" | "extra" | "remove"

export function chooseBurst(
  state: BurstChoices,
  anchor: string,
  id: string,
  intent: ChoiceIntent,
): BurstChoices {
  if (!anchor || !id || anchor === id) return state
  const { replacement, extras } = state[anchor] ?? { extras: [] }
  const keepOthers = extras.filter((fid) => fid !== id)
  const choice: BurstChoice =
    intent === "current"
      ? { extras }
      : intent === "switch"
        ? { replacement: id, extras: keepOthers }
        : {
            replacement: replacement === id ? undefined : replacement,
            extras: intent === "extra" && !extras.includes(id) ? [...extras, id] : keepOthers,
          }
  const next = { ...state }
  if (choice.replacement || choice.extras.length) next[anchor] = choice
  else delete next[anchor]
  return next
}

export function burstChanges(state: BurstChoices, flagged: number) {
  const swaps: [string, string][] = []
  const additions: [string, string][] = []
  for (const [anchor, { replacement, extras }] of Object.entries(state)) {
    if (replacement) swaps.push([anchor, replacement])
    for (const id of extras) additions.push([anchor, id])
  }
  const after = flagged + additions.length
  return {
    swaps,
    additions,
    after,
    count: swaps.length + additions.length,
    request: additions.length ? { swaps, additions, flagged_after: after } : { swaps },
  }
}

export type SwitchResult = { undo: string; swapped: number; added?: number; flagged: number }
export function burstReceipt({ swapped, added, flagged }: SwitchResult) {
  const count = (n: number) => n.toLocaleString() + (n === 1 ? " photo" : " photos")
  return [
    swapped ? "Switched " + count(swapped) : "",
    added ? "Added " + count(added) : "",
    flagged.toLocaleString() + " flagged",
  ]
    .filter(Boolean)
    .join(" · ")
}

export type NamedBurst = { intent: "both" | "replace"; names: [string, string] }

// Stop filename-like mistakes here, before an unrelated intent or provider
// could interpret a file number as an edit amount or a gallery size.
export function namedBurst(text: string): NamedBurst | "clarify" | undefined {
  const q = text
    .trim()
    .replace(/^(?:(?:please|can you|could you|hey)\s+)+/i, "")
    .replace(/[.!?]+$/, "")
  if (!/^(keep|flag|replace|use|swap)\s/i.test(q)) return
  const file = '("[^"\\n]{1,255}"|[A-Za-z0-9_-]{1,245}(?:\\.[A-Za-z0-9]{2,8})?)'
  const add = new RegExp(
    "^(?:keep|flag)\\s+(?:both\\s+)?" + file + "(?:\\s+(?:and|&)\\s+|,\\s*)" + file + "$",
    "i",
  ).exec(q)
  const replace = new RegExp("^replace\\s+" + file + "\\s+with\\s+" + file + "$", "i").exec(q)
  const use = new RegExp("^use\\s+" + file + "\\s+instead of\\s+" + file + "$", "i").exec(q)
  const match = add ?? replace ?? use
  const looksNamed = /(?:[a-z_-]+\d{2,}|[a-z0-9_-]+\.(?:arw|nef|cr[23]|dng|jpe?g|heic|raf|orf|rw2)\b)/i.test(
    q,
  )
  if (match) {
    const [a, b] = match.slice(1).map((name) => name.replace(/^"|"$/g, ""))
    const valid = (s: string) =>
      s.length <= 255 && !/[\\/]/.test(s) && (/\d{2,}/.test(s) || /\.[a-z0-9]{2,8}$/i.test(s))
    if (valid(a) && valid(b) && a.toLowerCase() !== b.toLowerCase())
      return { intent: add ? "both" : "replace", names: use ? [b, a] : [a, b] }
  }
  if (looksNamed && /^(?:(?:keep|flag) (?:both |.*(?: and | & |,))|replace |swap |use .* instead)/i.test(q))
    return "clarify"
}
