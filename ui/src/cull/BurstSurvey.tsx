import { useCallback, useEffect, useMemo, useState } from "react"

import { Button } from "../components/ui/button.tsx"
import { api, previewUrl, type Frame } from "../lib/api.ts"

type SurveyFrame = {
  id: string
  filename: string
  width: number | null
  height: number | null
  pick: number | null
  rating: number | null
  eyes: string | null
  blink: boolean
  sharpness: number
  sharp: boolean
}

type SurveyPayload = {
  shoot_id: string
  count: number
  best_id: string | null
  frames: SurveyFrame[]
  can_undo: boolean
}

export function BurstSurvey({
  shootId,
  frames,
  activeId,
  selectedIds,
  layout,
  onLayout,
  onFrames,
  onFlag,
}: {
  shootId: string
  frames: Frame[]
  activeId: string
  selectedIds: string[]
  layout: "2up" | "4up"
  onLayout: (layout: "2up" | "4up") => void
  onFrames: (frames: Frame[]) => void
  onFlag: (frameId: string, body: { pick?: number; rating?: number }) => void
}) {
  const [survey, setSurvey] = useState<SurveyPayload | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const ids = useMemo(() => {
    const selected = frames.filter((frame) => selectedIds.includes(frame.id))
    if (selected.length >= 2) return selected.map((frame) => frame.id)
    const active = frames.find((frame) => frame.id === activeId)
    if (active?.group_id) {
      const mates = frames.filter((frame) => frame.group_id === active.group_id)
      if (mates.length >= 2) return mates.map((frame) => frame.id)
    }
    return frames.slice(0, layout === "4up" ? 4 : 2).map((frame) => frame.id)
  }, [frames, selectedIds, activeId, layout])

  const load = useCallback((signal?: AbortSignal) => {
    const query = new URLSearchParams({ frame_id: activeId })
    return api<SurveyPayload>(`/shoots/${shootId}/burst-survey?${query}`, {signal}).then(payload => {
      if (!signal?.aborted) setSurvey(payload)
    })
  }, [shootId, activeId])

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal).catch((err: Error) => !controller.signal.aborted && setNote(err.message))
    return () => controller.abort()
  }, [load, frames.length])

  const shown = (survey?.frames || [])
    .filter((row) => ids.includes(row.id) || ids.length < 2)
    .slice(0, layout === "4up" ? 4 : 2)
  const tiles = shown.length ? shown : (survey?.frames || []).slice(0, layout === "4up" ? 4 : 2)

  async function pickBest() {
    setBusy(true)
    try {
      const result = await api<{ frames: Frame[]; best_id: string }>(`/shoots/${shootId}/burst-survey/pick-best`, {
        method: "POST",
        body: JSON.stringify({ frame_id: activeId, frame_ids: tiles.map((row) => row.id), best_id: survey?.best_id }),
      })
      const next = frames.map((frame) => result.frames.find((item) => item.id === frame.id) || frame)
      onFrames(next)
      setNote("Picked the best frame and rejected the rest.")
      await load()
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Could not pick the best frame.")
    } finally {
      setBusy(false)
    }
  }

  async function undoPick() {
    setBusy(true)
    try {
      const result = await api<{ frames: Frame[] }>(`/shoots/${shootId}/burst-survey/undo`, { method: "POST" })
      const next = frames.map((frame) => result.frames.find((item) => item.id === frame.id) || frame)
      onFrames(next)
      setNote("Restored the previous flags.")
      await load()
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Nothing to undo.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="burst-survey">
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--line)] px-3 py-2">
        <button type="button" className="toolbar-btn" data-testid="survey-2up" data-active={layout === "2up" ? "true" : "false"} onClick={() => onLayout("2up")}>
          2-Up
        </button>
        <button type="button" className="toolbar-btn" data-testid="survey-4up" data-active={layout === "4up" ? "true" : "false"} onClick={() => onLayout("4up")}>
          4-Up
        </button>
        <Button size="sm" variant="primary" data-testid="pick-best-reject" disabled={busy || tiles.length < 2} onClick={() => void pickBest()}>
          Pick Best & Reject Rest
        </Button>
        <Button size="sm" data-testid="pick-best-undo" disabled={busy || !survey?.can_undo} onClick={() => void undoPick()}>
          Undo
        </Button>
        {note && (
          <span className="text-[12px] text-[var(--muted)]" data-testid="burst-survey-note">
            {note}
          </span>
        )}
      </div>
      <div className={`grid min-h-0 flex-1 gap-2 p-2 ${layout === "4up" ? "grid-cols-2" : "grid-cols-2"}`} data-testid="burst-survey-grid">
        {tiles.map((row) => {
          const frame = frames.find((item) => item.id === row.id)
          return (
            <article key={row.id} className="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-md border border-[var(--line)] bg-black" data-testid="burst-survey-tile">
              <div className="relative min-h-0 flex-1 overflow-hidden" data-photo-stage="">
                <img
                  src={previewUrl(row.id, "full")}
                  alt={row.filename}
                  data-photo-img=""
                  className="absolute inset-0 h-full w-full object-contain"
                />
              </div>
              <div className="flex shrink-0 flex-col gap-1 border-t border-[var(--line)] bg-[#121214] px-2 py-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-[11px] text-[var(--ink)]">{row.filename}</span>
                  <span className="num text-[10px] text-[var(--muted)]">{row.sharpness.toFixed(1)}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  <span className={`rounded px-1.5 py-0.5 text-[10px] ${row.sharp ? "bg-[#12302f] text-[var(--accent-tint)]" : "bg-white/10 text-[var(--warn)]"}`}>
                    {row.sharp ? "Sharp" : "Soft"} {row.sharpness.toFixed(1)}
                  </span>
                  <span className={`rounded px-1.5 py-0.5 text-[10px] ${row.blink ? "bg-white/10 text-[var(--bad)]" : "bg-[#12302f] text-[var(--good)]"}`} data-testid="survey-blink">
                    {row.blink ? "Blink" : "Eyes Open"}
                  </span>
                  {[1, 2, 3, 4, 5].map((star) => (
                    <button
                      key={star}
                      type="button"
                      className={`text-[11px] ${(frame?.rating || row.rating || 0) >= star ? "text-[var(--warn)]" : "text-[var(--faint)]"}`}
                      data-testid={`survey-star-${star}`}
                      onClick={() => onFlag(row.id, { rating: star })}
                    >
                      ★
                    </button>
                  ))}
                  <button type="button" className="rounded bg-white/10 px-1.5 py-0.5 text-[10px]" data-testid="survey-pick" onClick={() => onFlag(row.id, { pick: 1 })}>
                    Pick
                  </button>
                  <button type="button" className="rounded bg-white/10 px-1.5 py-0.5 text-[10px]" data-testid="survey-reject" onClick={() => onFlag(row.id, { pick: -1 })}>
                    Reject
                  </button>
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </div>
  )
}
