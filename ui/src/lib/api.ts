export type Shoot = {
  workflow?: "import" | "cull" | "edit" | "edit_only" | null
  finished?: number
  pick_count?: number
  edited_count?: number
  covers?: string[]
  chosen_cover?: string | null
  cover_id?: string | null
  id: string
  name: string
  path: string
  status: string
  preset_id: string
  preset_version: string
  frame_count: number
  consistency_score: number | null
  last_ingest_at: string | null
  shot_at: string | null
  created_at: string
  update_notice?: {
    to_version: string
    from_version: string
    delta_pct: number
    metric: string
    sample?: boolean
  } | null
}

export type Frame = {
  has_edit?: 0 | 1
  id: string
  filename: string
  path: string
  camera: string | null
  camera_group?: number | null
  lens: string | null
  iso: number | null
  shutter: string | null
  aperture: number | null
  focal: number | null
  captured_at: string | null
  width: number | null
  height: number | null
  bit_depth: number | null
  compressed: number
  preview_only: number
  group_id: string | null
  scene_id: string | null
  eyes: string | null
  open_eye_alternate_id?: string | null
  faces?: { main:boolean; person_key?:string|null; eyes_unmeasured?:boolean; eye_open_score?:number|null; bbox: [number,number,number,number] | null }[]
  blink_faces?: { face_idx?: number; person_key?: string | null; bbox?: number[]; eye_open_score?: number; donor_frame_id?: string | null }[] | null
  patchable?: boolean | number | null
  blink_patch?: { id: string; sources?: {bbox:number[]; donor_frame_id:string}[]; donor_frame_id?: string | null; region?: number[] | null; regions?: number[][] | null; proof?: string } | null
  focus: number | null
  blur: number | null
  exposure_badge: string | null
  misfire: number | null
  duplicate_of?: string | null
  cull_score: number | null
  rating: number | null
  pick: number | null
  label: string | null
  reasons: string[] | null
  locked_manual: number
  user_pick?: number | null
  user_rating?: number | null
  as_shot_temp: number | null
  parent_photo_id?: string | null
  is_retouched_copy?: boolean | number | null
  badge?: string | null
  retouch_recipe_json?: Record<string, unknown> | null
}

export type SliderRow = {
  individual_value?: number
  name: string
  predicted: number
  anchor: number
  band_lo: number
  band_hi: number
  clamped: boolean
  override: number | null
  value: number
  source: string
  locked: boolean
}

export type Prediction = {
  frame_id: string
  prediction_id: string
  preset: string
  model_version: string
  sliders: SliderRow[]
  guardrails: string[]
  before_path: string | null
  after_path: string | null
  crop?: {
    aspect?: string
    portrait?: boolean
    angle?: number
    constrain?: boolean
    rotation?: number
    flip_h?: boolean
    flip_v?: boolean
    crop?: { left: number; top: number; right: number; bottom: number } | null
    spots?: { id: string; x: number; y: number; r: number; feather: number; sx?: number | null; sy?: number | null }[]
    user?: boolean
  } | null
  intensity?: number
  local?: LocalAdjust | null
}

export type LocalAdjust = {
  face_light: number
  subject: number
  background: number
  skin: number
  enabled?: boolean
}

export type StraightenResult = {
  frame_id: string
  shoot_id: string
  angle: number
  confidence: number
  apply: boolean
  tilt?: number | null
  crop?: Prediction["crop"]
}

export type SmartCropResult = {
  frame_id: string
  shoot_id: string
  preset: string
  crop?: { left: number; top: number; right: number; bottom: number } | null
  faces: number
  heads_kept: boolean
  recipe?: Prediction["crop"]
}

export type IntensityResult = {
  shoot_id: string
  intensity: number
  frames: string[]
  count: number
}

export type MatchLookResult = {
  shoot_id: string
  reference_id: string
  frames: { frame_id: string; sliders: Record<string, number> }[]
  count: number
}

export type LocalAdjustResult = {
  frame_id: string
  shoot_id: string
  local: LocalAdjust
  after_path: string | null
}

export type PresetInfo = {
  id: string
  name: string
  display_name: string
  version: string
  status: string
  starter?: boolean
}

export type Job = {
  id: string
  status: string
  progress: number
  step: string
  message: string
  error: string | null
  result?: Record<string, unknown>
}

export class ApiError extends Error {
  code?: string
  status: number
  constructor(message: string, status: number, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const send = () => fetch(`/engine${path}`, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers || {}),
    },
  })
  let response = await send()
  let text = await response.text()
  // Only replay a catalog read on the desktop proxy's connection failure.
  // An export or edit may already have been accepted before a disconnect.
  if (response.status === 502 && text.startsWith("Engine is not accepting connections.") &&
      (init?.method ?? "GET") === "GET" && /^\/shoots\/[^/?]+\/frames(?:\?|$)/.test(path)) {
    response = await send()
    text = await response.text()
  }
  let data: { detail?: string | { message?: string; code?: string } } | null = null
  if (text) {
    try {
      data = JSON.parse(text) as { detail?: string | { message?: string; code?: string } }
    } catch {
      if (response.status === 502 && text.startsWith("Engine is not accepting connections.")) {
        throw new ApiError("Lost connection to the local engine. Reopen the shoot to reconnect.", 502)
      }
      if (!response.ok) {
        throw new ApiError("The engine returned an unreadable response.", response.status)
      }
      throw new ApiError("The engine returned an unreadable response.", response.status || 500)
    }
  }
  if (!response.ok) {
    const detail = data?.detail
    const message = typeof detail === "string" ? detail : detail?.message || response.statusText || "Request failed."
    const code = typeof detail === "object" ? detail?.code : undefined
    throw new ApiError(message, response.status, code)
  }
  return data as T
}

/** Call an endpoint that may not exist yet. Missing routes return null instead of throwing. */
export async function apiMaybe<T>(path: string, init?: RequestInit): Promise<T | null> {
  try {
    return await api<T>(path, init)
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 405 || err.status === 501)) return null
    if (err instanceof SyntaxError) return null
    throw err
  }
}

export function previewUrl(frameId: string, tier: "screen" | "full" | "original" = "screen", rev?: number | string | null): string {
  const params = new URLSearchParams()
  if (tier !== "screen") params.set("tier", tier)
  if (rev != null && rev !== "" && rev !== 0) params.set("v", String(rev))
  const query = params.toString()
  return query ? `/engine/frames/${frameId}/preview?${query}` : `/engine/frames/${frameId}/preview`
}

export function renderUrl(frameId: string, which: "before" | "after", rev: number, geometry = true): string {
  const plain = which === "after" && !geometry ? "&geometry=0" : ""
  return `/engine/frames/${frameId}/render?which=${which}&rev=${rev}${plain}`
}

export async function cancelJob(jobId: string): Promise<Job> {
  return api<Job>(`/job/${jobId}`, { method: "POST", body: JSON.stringify({ action: "cancel" }) })
}

export async function waitJob(jobId: string, onTick?: (job: Job) => void, signal?: AbortSignal): Promise<Job> {
  for (let i = 0; signal || i < 600; i += 1) {
    const job = await api<Job>(`/jobs/${jobId}`, { signal })
    onTick?.(job)
    if (job.status === "done") return job
    if (job.status === "cancelled") throw new ApiError("Cancelled", 499, "E-JOB")
    if (job.status === "error") throw new ApiError(job.error || "Job failed", 500, "E-JOB")
    await new Promise((resolve) => setTimeout(resolve, 400))
  }
  throw new ApiError("Job timed out", 504, "E-JOB")
}
