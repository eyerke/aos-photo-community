import { api } from "./api.ts"
import type { Frame } from "./studioTools.ts"

export type AuditTopic = "all" | "time" | "bursts" | "stars"
export type CullAudit = {
  revision: string
  summary: {
    total: number
    flagged: number
    unscored: number
    fiveStarOutside: number
    gapPeriods: number
    untimed: number
    missingBursts: number
    ungrouped: number
    flaggedEyeWarnings: number
    flaggedEyesUncertain: number
    flaggedSoft: number
    candidates: number
    stars: number
    time: number
    bursts: number
  }
  items: {
    id: string
    reasons: AuditTopic[]
    eyeWarning: boolean
    eyesUncertain: boolean
    soft: boolean
    exposure: "underexposed" | "overexposed" | null
  }[]
}
export type AuditRequest = CullAudit & {
  sid: string
  chat: string
  focus: AuditTopic
  chosen?: string[]
  preview?: AuditPreview
}
export type FlagProposal = {
  approval: string
  before: number
  after: number
  ids: string[]
  preserve?: string[]
  leaving?: string[]
  retained?: string[]
  undo: string | null
}

export function auditQuestion(text: string, inCull: boolean): AuditTopic | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|hey) )+/, "")
    .replace(/[.!?]+$/, "")
  if (
    /^(?:(?:audit|check|double[ -]?check|review) (?:my |this |our |the )?(?:cull|flags|shortlist)(?: for (?:gaps|missing moments|missed photos|omissions))?|(?:what|which photos|what moments) (?:did (?:i|we|you) miss|have (?:i|we|you) missed) (?:in|from) (?:my |this |the |our )?(?:cull|shortlist|shoot)|(?:find|show me|look for) (?:any |the )?(?:missed photos|missed moments|gaps in (?:my |the )?(?:cull|shortlist)))$/.test(
      q,
    )
  )
    return "all"
  if (!inCull) return
  if (
    /^(?:what should (?:i|we) (?:look at|review|check) first|where should (?:i|we) start|show me what needs attention)$/.test(
      q,
    )
  )
    return "all"
  if (
    /^(?:show me |find |check |review )?(?:the |my )?(?:missed |omitted |missing )(?:five|5)[ -]?stars?(?: photos)?$/.test(
      q,
    )
  )
    return "stars"
  if (
    /^(?:(?:what|which photos|what moments) did (?:i|we|you) miss|did (?:i|we|you) miss anything|(?:show me |find )?(?:what (?:i|you|we) missed|missed shots))$/.test(
      q,
    )
  )
    return "all"
  if (
    /^(?:show me |find |check |review )?(?:the |my )?(?:missed |omitted )?(?:five|5)[ -]?stars?(?: photos)? (?:outside (?:the |my )?(?:shortlist|cut)|(?:we|i|you) missed|left out)$/.test(
      q,
    )
  )
    return "stars"
  if (/^(?:show me |find |check |review )?(?:the |my )?(?:missed|uncovered|unflagged) bursts$/.test(q))
    return "bursts"
  if (
    /^(?:show me |find |check |review )?(?:the |my )?(?:gaps in the day|time gaps|missing time periods)$/.test(
      q,
    )
  )
    return "time"
}

export function auditReport(s: CullAudit["summary"]) {
  const count = (n: number, s: string) => n.toLocaleString() + " " + s + (n === 1 ? "" : "s")
  const gaps = [
    s.fiveStarOutside && count(s.fiveStarOutside, "five-star photo") + " outside the cut",
    s.gapPeriods && count(s.gapPeriods, "ten-minute gap"),
    s.missingBursts && count(s.missingBursts, "burst") + " without a flag",
  ].filter(Boolean)
  const risks = [
    s.flaggedEyeWarnings && count(s.flaggedEyeWarnings, "eye warning"),
    s.flaggedEyesUncertain && s.flaggedEyesUncertain + " with uncertain eyes",
    s.flaggedSoft && s.flaggedSoft + " with possible blur",
  ].filter(Boolean)
  const limits = [
    s.unscored && s.unscored + " unscored",
    s.untimed && s.untimed + " without time",
    s.ungrouped && s.ungrouped + " ungrouped",
  ].filter(Boolean)
  return [
    s.time
      ? "I’d start with " + count(s.time, "gap") + " in coverage. I found a frame to check for each."
      : s.stars
        ? "I’d check the five-star photos outside your cut first."
        : s.bursts
          ? "I’d check the bursts without a flag first."
          : s.flaggedEyeWarnings
            ? "I’d check expressions before delivery."
            : "Checked " + count(s.flagged, "flag") + " across " + count(s.total, "photo") + ".",
    gaps.length ? gaps.join(" · ") + "." : "No gaps found in the available ratings, times or burst groups.",
    risks.length ? "Across " + count(s.flagged, "flag") + ", " + risks.join(" · ") + "." : "",
    limits.length ? "Incomplete evidence · " + limits.join(" · ") + "." : "",
    s.candidates
      ? count(s.candidates, "photo") + " to review across " + count(s.total, "capture") + ". Flags unchanged."
      : gaps.length
        ? "No eligible additions. Check protected decisions and skipped frames."
        : "This check can’t judge every expression.",
  ]
    .filter(Boolean)
    .join("\n")
}

export type AuditPage = { visible: string[]; marked: string[]; start: number; total: number }
export type AuditSelection = { ids: string[]; exchange: boolean } | { error: string }
export type AuditPreview = { index?: number; proposal: FlagProposal; page: number; topic: AuditTopic }

const positions = ["first", "second", "third", "fourth", "fifth", "sixth"]
const clarify = "Use the numbers on this page, or select photos and ask me to bring back the selected ones."

// Only references the active gallery. A number here is a visible label, never
// a new delivery target, an index in the entire shoot or an implicit approval.
export function auditFollowup(text: string, page: AuditPage, count: number): AuditSelection | undefined {
  let q = text
    .trim()
    .toLowerCase()
    .replace(/[’]/g, "'")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|let's|hey) )+/, "")
    .replace(/[.!?]+$/, "")
  if (
    /^(?:restore (?:my |the )?(?:previous|last|original)|keep (?:all )?(?:my |the )?(?:five|5)[ -]?star|keep all (?:my |the )?(?:flagged|edited|photos))/.test(
      q,
    )
  )
    return
  if (
    !/^(?:(?:bring|put|add) (?:back|in)|(?:put|bring)(?= .+ back\b)|restore|include|add|swap in|flag|keep) /.test(
      q,
    )
  )
    return
  const limit = q.match(
    /(?:,? (?:and |but )?)(?:keep (?:it |me |us |the (?:cut|total|count) )?at (\d[\d,]*)|(?:stay at|keep it to) (\d[\d,]*)|keep (\d[\d,]*) (?:photos )?(?:in )?total|(?:keep|hold) (?:the )?(?:(?:same|current) (?:count|total|number)|(?:count|total|number) (?:the )?same)|(?:without (?:changing|increasing)|don't (?:change|increase)) (?:the )?(?:total|count))(?: photos)?$/,
  )
  if (limit) q = q.slice(0, limit.index)
  const exchange = !!limit || q.startsWith("swap in ")
  const target = limit?.[1] || limit?.[2] || limit?.[3]
  const subject = q
    .replace(
      /^(?:bring back|put back|add back|swap in|bring in|put|bring|restore|include|flag|add|keep) /,
      "",
    )
    .replace(/ back$/, "")
    .replace(/^(?:the )?(?:photos? |shots? |frames? )?/, "")
  // An unqualified "keep 2" can mean the second photo or a new shoot-wide count.
  const bare = q.match(/^(?:keep|add) (\d+)$/)
  if (
    !exchange &&
    bare &&
    Number(bare[1]) >= page.start &&
    Number(bare[1]) < page.start + page.visible.length
  ) {
    return {
      error:
        "For a photo, say “Bring back #" +
        bare[1] +
        "”. For a new shortlist, say “Cull to " +
        bare[1] +
        " photos”.",
    }
  }
  // Leave standalone cull-size and other editing commands to their own routers.
  if (!exchange && /^(?:keep|add) \d+(?: photos?| shots?| frames?|%| percent)?$/.test(q)) return
  if (
    !/^(?:#?\d|first\b|second\b|third\b|fourth\b|fifth\b|sixth\b|last\b|my selection\b|selected\b|checked\b|these\b|those\b|all\b|both\b|them\b)/.test(
      subject,
    )
  )
    return /^(?:bring back|swap in|put back|restore) /.test(q) ? { error: clarify } : undefined
  if (
    target &&
    (!/^(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(target) || Number(target.replaceAll(",", "")) !== count)
  )
    return {
      error:
        "The current shortlist has " + count + " flags. I can keep that count or add the photos you choose.",
    }
  let ids: string[]
  if (/^(?:(?:selected|checked)(?: photos| ones| shots)?|my selection)$/.test(subject)) {
    ids = page.marked
  } else if (
    /^(?:all (?:of )?(?:these |the )?(?:photos )?(?:on )?this page|(?:these|those)(?: photos)? on this page)$/.test(
      subject,
    )
  ) {
    ids = page.visible
  } else if (/^(?:(?:all (?:of )?)?(?:these|those|them)(?: photos)?|both|all)$/.test(subject)) {
    if (page.total !== page.visible.length || page.marked.length || (subject === "both" && page.total !== 2))
      return { error: clarify }
    ids = page.visible
  } else {
    const parts = subject
      .split(/\s*(?:,\s*(?:and )?| and | & )\s*/)
      .map((t) => t.replace(/^the /, "").replace(/ (?:one|photo|shot)$/, ""))
    ids = []
    for (const part of parts) {
      const index =
        part === "last"
          ? page.visible.length - 1
          : /^#?[1-9]\d*$/.test(part)
            ? Number(part.replace("#", "")) - page.start
            : positions.indexOf(part)
      const id = page.visible[index]
      if (!id || ids.includes(id)) return { error: clarify }
      ids.push(id)
    }
  }
  if (!ids.length || ids.length > 250) return { error: clarify }
  return { ids, exchange }
}

export function checkFlagPreview(
  p: FlagProposal,
  count: number,
  ids: string[],
  exchange: boolean,
  photos: Set<string>,
) {
  const invalid = () => {
    throw Error("Refresh the cull and review the photos again.")
  }
  if (
    !p?.approval ||
    p.undo ||
    p.before !== count ||
    p.after !== count + (exchange ? 0 : ids.length) ||
    !Array.isArray(p.ids) ||
    p.ids.length !== ids.length ||
    !ids.length ||
    new Set(ids).size !== ids.length ||
    p.ids.some((id, i) => id !== ids[i] || !photos.has(id))
  )
    invalid()
  if (!exchange) {
    if (p.leaving || p.retained) invalid()
    return
  }
  const { leaving, retained } = p
  const incoming = new Set(ids)
  if (
    !Array.isArray(leaving) ||
    leaving.length !== ids.length ||
    new Set(leaving).size !== ids.length ||
    !Array.isArray(retained) ||
    retained.length !== ids.length ||
    [...leaving, ...retained].some((id) => incoming.has(id) || !photos.has(id)) ||
    retained.some((id) => leaving.includes(id))
  )
    invalid()
}

export async function previewFlags(
  request: AuditRequest,
  frames: Frame[],
  ids: string[],
  exchange: boolean,
  preserve?: string[],
) {
  const proposed = await api<FlagProposal>("/studio/" + request.sid + "/cull-audit", {
    method: "POST",
    body: JSON.stringify({
      action: exchange ? "previewExchange" : "preview",
      ids,
      preserve,
      revision: request.revision,
    }),
  })
  checkFlagPreview(proposed, request.summary.flagged, ids, exchange, new Set(frames.map((f) => f.id)))
  if (
    JSON.stringify(proposed.preserve) !== JSON.stringify(preserve) ||
    preserve?.some((id) => proposed.leaving?.includes(id))
  )
    throw Error("Check the flags before trying another swap.")
  return proposed
}
