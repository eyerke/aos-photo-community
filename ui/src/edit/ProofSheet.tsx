import { useEffect, useRef, useState } from "react"
import { Check, CircleAlert, Flag, ScanEye } from "lucide-react"
import { api, previewUrl, renderUrl } from "../lib/api.ts"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"

type Proof = {
  id: string
  filename: string
  pick: number | null
  blocked: string | null
  issues: string[]
  rendered: boolean
  highlights: number | null
  shadows: number | null
}
const filters = ["All", "Picks", "Selected", "Review", "Blocked"] as const
const matches = (p: Proof, filter: string) => {
  if (filter === "Picks") return p.pick === 1
  if (filter === "Review") return p.issues.length > 0 && !p.blocked
  if (filter === "Blocked") return !!p.blocked
  return true
}

export function ProofSheet({
  shootId,
  rev,
  selected,
  close,
  edit,
  deliver,
}: {
  shootId: string
  rev: number
  selected: string[]
  close: () => void
  edit: (id: string) => void
  deliver: (ids: string[]) => void
}) {
  const [rows, setRows] = useState<Proof[]>()
  const [error, setError] = useState("")
  const [filter, setFilter] = useState<(typeof filters)[number]>("All")
  const [before, setBefore] = useState(false)
  const grid = useRef<HTMLDivElement>(null)
  useEffect(() => { if (grid.current?.parentElement) grid.current.parentElement.scrollTop = 0 }, [filter])
  const draftKey = "aos-proof-" + shootId
  const [chosen, setChosen] = useState(new Set<string>())
  useEffect(() => {
    const request = new AbortController()
    api<{ frames: Proof[] }>(`/shoots/${shootId}/proof`, { signal: request.signal })
      .then(({ frames }) => {
        if (request.signal.aborted) return
        setRows(frames)
        // A new filmstrip batch takes priority over a previous proof draft.
        let selection: Set<string> | undefined
        if (selected.length > 1) selection = new Set(selected)
        else {
          try {
            const ids = JSON.parse(sessionStorage.getItem(draftKey) ?? "null")
            if (Array.isArray(ids)) selection = new Set(ids)
          } catch {
            /* session storage may be unavailable */
          }
        }
        setChosen(
          new Set(frames.filter((p) => !p.blocked && (selection ? selection.has(p.id) : p.pick === 1)).map((p) => p.id)),
        )
      })
      .catch((err) => {
        if (!request.signal.aborted) setError(err.message)
      })
    return () => request.abort()
  }, [shootId, selected, draftKey])
  const all = rows ?? []
  const visible = all.filter((p) => (filter === "Selected" ? chosen.has(p.id) : matches(p, filter)))
  const possible = visible.filter((p) => !p.blocked)
  const checked = possible.length > 0 && possible.every((p) => chosen.has(p.id))
  const flagged = all.filter((p) => chosen.has(p.id) && p.issues.length).length
  function toggle(items: Proof[], include: boolean) {
    const next = new Set(chosen)
    for (const p of items) {
      if (include) next.add(p.id)
      else next.delete(p.id)
    }
    setChosen(next)
    try {
      sessionStorage.setItem(draftKey, JSON.stringify([...next]))
    } catch {
      /* Keep in-memory choices. */
    }
  }
  return (
    <Modal
      open
      xl
      title="Proof sheet"
      testId="proof-sheet"
      onOpenChange={(v) => {
        if (!v) close()
      }}
      footer={
        <div className="flex flex-wrap items-center gap-3">
          <span aria-live="polite" className="mr-auto text-xs text-[var(--muted)]">
            {chosen.size} selected{flagged > 0 && <button className="text-[var(--warn)]" onClick={() => setFilter("Review")}> · {flagged} to review</button>}
          </span>
          <Button onClick={close}>Close</Button>
          <Button
            variant="primary"
            data-testid="proof-export"
            disabled={!chosen.size}
            onClick={() => deliver(all.filter((p) => chosen.has(p.id)).map((p) => p.id))}
          >
            Export {chosen.size}…
          </Button>
        </div>
      }
    >
      {!rows ? (
        <p role="status">{error || "Checking original files and measuring edited previews…"}</p>
      ) : (
        <>
          <div className="proof-controls" ref={grid}>
          <div className="flex flex-wrap items-center gap-2 border-b border-[var(--line-strong)] pb-3">
            {filters.map((name) => (
              <Button
                size="sm"
                key={name}
                variant={filter === name ? "primary" : "ghost"}
                aria-pressed={filter === name}
                onClick={() => setFilter(name)}
              >
                {name}{" "}
                <span className="num">{name === "Selected" ? chosen.size : all.filter((p) => matches(p, name)).length}</span>
              </Button>
            ))}
            <Button className="ml-auto" size="sm" aria-pressed={before} onClick={() => setBefore(!before)}>
              <ScanEye size={15} />
              {before ? "Show edits" : "Show originals"}
            </Button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 py-3 text-xs">
            <span>{before ? "Before editing" : "Edited previews"} · Open a photo to adjust it.</span>
            <div className="flex items-center gap-4">
              <button
                className="text-[var(--muted)] hover:text-[var(--ink)]"
                onClick={() => {
                  const picks = all.filter((p) => p.pick === 1 && !p.blocked)
                  const ids = new Set(picks.map((p) => p.id))
                  setChosen(ids)
                  try {
                    sessionStorage.removeItem(draftKey)
                  } catch {
                    /* optional */
                  }
                }}
              >
                Use picks
              </button>
              <button
                className="text-[var(--accent-tint)] disabled:opacity-50"
                disabled={!possible.length}
                onClick={() => toggle(possible, !checked)}
              >
                {checked ? "Deselect visible" : "Select visible"}
              </button>
            </div>
          </div>
          </div>
          {!visible.length && <p className="py-12 text-center">No photos in this view.</p>}
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,250px),1fr))] gap-3">
            {visible.map((p) => (
              <article
                key={p.id}
                className={`overflow-hidden rounded-md border bg-[var(--base)] ${chosen.has(p.id) ? "border-[var(--accent-tint)]" : "border-[var(--line-strong)]"}`}
              >
                <button className="block w-full bg-black" aria-label={`Develop ${p.filename}`} onClick={() => edit(p.id)}>
                  <img
                    className="aspect-[3/2] w-full object-contain"
                    loading="lazy"
                    src={p.rendered ? renderUrl(p.id, before ? "before" : "after", rev) : previewUrl(p.id)}
                    alt={p.filename}
                  />
                </button>
                <div className="space-y-2 p-3">
                  <label className="flex items-center gap-2 text-[var(--ink)]">
                    <input
                      type="checkbox"
                      className="size-4 accent-[var(--accent)]"
                      disabled={!!p.blocked}
                      checked={chosen.has(p.id)}
                      onChange={(e) => toggle([p], e.target.checked)}
                    />
                    <span className="truncate">{p.filename}</span>
                    {p.pick === 1 && (
                      <Flag className="ml-auto shrink-0 text-[var(--accent-tint)]" size={14} aria-label="Pick" />
                    )}
                    {p.pick === -1 && <span className="ml-auto text-xs text-[var(--muted)]">Reject</span>}
                  </label>
                  <div
                    className="flex items-center gap-1.5 text-xs"
                    style={{ color: p.blocked ? "var(--bad)" : p.issues.length ? "var(--warn)" : "var(--good)" }}
                  >
                    {p.blocked || p.issues.length ? <CircleAlert size={14} /> : <Check size={14} />}
                    {p.blocked || p.issues.join(" · ") || "No warnings"}
                  </div>
                </div>
              </article>
            ))}
          </div>
        </>
      )}
    </Modal>
  )
}
