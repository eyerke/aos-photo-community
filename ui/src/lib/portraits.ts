export type Vote = "keep" | "adjust" | "skip" | ""
export type Photo = {
  raw: string
  name: string
  scene?: string
  camera?: string
  scene_adjusted?: boolean
  priority: string
  reasons: string[]
  vote: Vote
  exposure: number
  temperature: number
  time: string | null
}
export type Score = {
  kept: number
  adjusted: number
  skipped: number
  reviewed: number
  untouched_fraction: number | null
}
export type Desk = {
  profiles: (Score & {name: string})[]
  current: string | null
  previous: string | null
  batches: (Score & {id: string; name: string; profile: string; total: number; cover: string | null})[]
  unavailable: string[]
  job?: {status: string; progress: number; message: string}
}
export type LightroomReceipt = {
  id: string
  state: "ready" | "interrupted"
  total: number
  backed: number
  unchanged: number
}
export type Review = Score & {
  parent?: string
  changed?: number
  lightroom?: LightroomReceipt | null
  lightroom_job?: string | null
  revision: string
  profile: string
  name: string
  linked: boolean
  records: Photo[]
}
export type Filter = Vote | "all" | "first"

export function visible(rows: Photo[], filter: Filter) {
  if (filter === "all") return rows
  return rows.filter(row => filter === "first" ? row.priority === "First" && !row.vote : row.vote === filter)
}

export function nextPhoto(rows: Photo[], filter: Filter, current: string) {
  const index = rows.findIndex(row => row.raw === current)
  const round = [...rows.slice(index + 1), ...rows.slice(0, index)]
  return visible(round, filter === "all" ? "" : filter)[0]?.raw ?? null
}

export function percent(score: Score) {
  return score.untouched_fraction == null ? "—" :
    (score.untouched_fraction * 100).toLocaleString(undefined, {maximumFractionDigits: 1}) + "%"
}

export function picture(batch: string, raw: string, kind: "after" | "before" | "thumb" = "after") {
  return `/engine/portraits/${encodeURIComponent(batch)}/photo/${raw}/${kind}`
}
