export type MustKeep = { source: "stars" | "story" } | { source: "files" | "photos"; photos: string[] }
export type KeepImpact = {
  ids: string[]
  recovered_ids: string[] | null
  displaced_ids: string[] | null
  extra_ids: string[] | null
  warning_ids: string[]
  exception_ids: string[]
}

export function keepLabel(source: MustKeep["source"]) {
  return { stars: "Five stars", story: "Saved story", files: "Named photos", photos: "Chosen photos" }[source]
}

// A previous engine may ignore a new constraint. Reject the preview before
// making the confirmation button available, even if the final count is correct.
export function checkKeep(
  request: MustKeep | undefined,
  plan: {
    must_keep?: KeepImpact | null
    five_star_ids?: string[]
    selected_ids: string[]
    warning_ids: string[]
  },
  ids: Set<string>,
) {
  const fail = () => {
    throw Error("Couldn’t verify the required photos. Refresh the shortlist before choosing.")
  }
  const valid = (list: string[]) =>
    Array.isArray(list) && new Set(list).size === list.length && list.every((id) => ids.has(id))
  if (plan.five_star_ids && !valid(plan.five_star_ids)) fail()
  const impact = plan.must_keep
  if (!request || !impact) {
    if (!!request !== !!impact) fail()
    return
  }
  const selected = new Set(plan.selected_ids)
  const required = new Set(impact.ids)
  const expected =
    request.source === "stars" ? plan.five_star_ids : request.source === "photos" ? request.photos : null
  if (
    !valid(impact.ids) ||
    !required.size ||
    impact.ids.some((id) => !selected.has(id)) ||
    (request.source === "stars" && !expected) ||
    (expected && (required.size !== expected.length || expected.some((id) => !required.has(id)))) ||
    (request.source === "files" && required.size !== request.photos.length)
  )
    fail()
  const warnings = new Set(plan.warning_ids)
  if (
    !valid(impact.warning_ids) ||
    !valid(impact.exception_ids) ||
    impact.warning_ids.length !== impact.ids.filter((id) => warnings.has(id)).length ||
    impact.warning_ids.some((id) => !required.has(id) || !warnings.has(id)) ||
    impact.exception_ids.some((id) => !required.has(id))
  )
    fail()
  const { recovered_ids: r, displaced_ids: d, extra_ids: e } = impact
  if (r === null && d === null && e === null) return
  if (
    !r ||
    !d ||
    !e ||
    !valid(r) ||
    !valid(d) ||
    !valid(e) ||
    r.some((id) => !required.has(id)) ||
    d.some((id) => selected.has(id)) ||
    e.some((id) => required.has(id) || !selected.has(id))
  )
    fail()
}
