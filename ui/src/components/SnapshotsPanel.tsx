import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react"

import { api } from "../lib/api.ts"
import { ShootAuditModal } from "./ShootAuditModal.tsx"
import "../styles/snapshots-audit.css"

type Snapshot = {
  id: string
  name: string
  created_at: string
  rating: number | null
  pick: number | null
}

type HistoryItem = {
  id: string
  at: string
  label: string
  kind: string
  deltas: string[]
  current: boolean
}

type SnapshotPayload = {
  snapshots: Snapshot[]
  history: HistoryItem[]
  can_undo: boolean
  can_redo: boolean
}

async function readSnapshots(frameId: string) {
  const data = await api<SnapshotPayload>(`/frames/${frameId}/snapshots`)
  if (!Array.isArray(data?.snapshots) || !Array.isArray(data.history) ||
      data.snapshots.some(item => !item?.id || typeof item.name !== "string") ||
      data.history.some(item => !item?.id || !Array.isArray(item.deltas))) {
    throw new Error("Couldn’t load this photo’s history.")
  }
  return data
}

function stamp(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
}

export function SnapshotsPanel({
  shootId,
  frameId,
  onRestored,
}: {
  shootId: string
  frameId: string
  onRestored?: () => void
}) {
  const panel = useRef<HTMLElement>(null)
  const revealChanges = useRef(false)
  const [name, setName] = useState("AI Baseline")
  const [payload, setPayload] = useState<SnapshotPayload | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [auditOpen, setAuditOpen] = useState(false)
  const [renameId, setRenameId] = useState<string | null>(null)
  const [renameValue, setRenameValue] = useState("")

  const load = useCallback(async () => {
    const next = await readSnapshots(frameId)
    revealChanges.current = true
    setPayload(next)
  }, [frameId])

  useLayoutEffect(() => {
    if (!revealChanges.current) return
    revealChanges.current = false
    panel.current?.scrollIntoView({ block: "nearest" })
  }, [payload])

  useEffect(() => {
    let live = true
    // A same-turn remount should not issue a stale read ahead of the live one.
    queueMicrotask(async () => {
      if (!live) return
      try {
        const next = await readSnapshots(frameId)
        if (live) {setError(null); setPayload(next)}
      } catch (err) {
        if (live) setError(err instanceof Error ? err.message : "Couldn’t load this photo’s history.")
      }
    })
    return () => {
      live = false
    }
  }, [frameId, attempt])

  async function run(work: () => Promise<unknown>, restored = false) {
    setBusy(true)
    setError(null)
    try {
      await work()
      if (restored) onRestored?.()
      try {
        await load()
      } catch {
        setPayload(null)
        setError("Change saved. Reload this photo’s history to see it.")
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "That snapshot action did not finish.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <section ref={panel} className="snap-panel" data-testid="snapshots-panel">
      <div className="snap-row">
        <h2>Snapshots</h2>
        <button type="button" className="ml-auto" data-testid="open-shoot-audit" onClick={() => setAuditOpen(true)}>
          Shoot audit
        </button>
      </div>
      <div className="snap-row" style={{ marginTop: 8 }}>
        <input
          data-testid="snapshot-name"
          value={name}
          maxLength={80}
          placeholder="Name this look"
          onChange={(event) => setName(event.target.value)}
        />
        <button
          type="button"
          data-testid="snapshot-save"
          disabled={busy || !payload || !name.trim()}
          onClick={() =>
            void run(() =>
              api(`/frames/${frameId}/snapshots`, { method: "POST", body: JSON.stringify({ name: name.trim() }) }),
            )
          }
        >
          Save
        </button>
      </div>
      {error && (
        <p className="snap-error" data-testid="snapshots-error" role="alert">
          {error}
          {!payload && <button type="button" className="ml-2 underline" onClick={()=>{
            setError(null)
            setAttempt(value=>value+1)
          }}>Retry</button>}
        </p>
      )}
      {payload && !payload.snapshots.length && <p className="snap-empty">No named snapshots yet.</p>}
      {!!payload?.snapshots.length && (
        <ul className="snap-list" data-testid="snapshot-list">
          {payload.snapshots.map((item) => (
            <li key={item.id} className="snap-item" data-testid={`snapshot-item-${item.id}`}>
              <div className="snap-item-main">
                {renameId === item.id ? (
                  <input
                    data-testid="snapshot-rename-input"
                    value={renameValue}
                    onChange={(event) => setRenameValue(event.target.value)}
                  />
                ) : (
                  <span className="snap-name" title={item.name}>{item.name}</span>
                )}
                <span className="snap-meta">{stamp(item.created_at)}</span>
              </div>
              <div className="snap-actions">
                <button
                  type="button"
                  data-testid={`snapshot-restore-${item.id}`}
                  disabled={busy}
                  onClick={() =>
                    void run(
                      () => api(`/frames/${frameId}/snapshots/${item.id}/restore`, { method: "POST", body: "{}" }),
                      true,
                    )
                  }
                >
                  Restore
                </button>
                {renameId === item.id ? (
                  <button
                    type="button"
                    data-testid="snapshot-rename-save"
                    disabled={busy || !renameValue.trim()}
                    onClick={() =>
                      void run(async () => {
                        await api(`/frames/${frameId}/snapshots/${item.id}`, {
                          method: "PATCH",
                          body: JSON.stringify({ name: renameValue.trim() }),
                        })
                        setRenameId(null)
                      })
                    }
                  >
                    Keep
                  </button>
                ) : (
                  <button
                    type="button"
                    data-testid={`snapshot-rename-${item.id}`}
                    onClick={() => {
                      setRenameId(item.id)
                      setRenameValue(item.name)
                    }}
                  >
                    Rename
                  </button>
                )}
                <button
                  type="button"
                  data-testid={`snapshot-delete-${item.id}`}
                  disabled={busy}
                  onClick={() => void run(() => api(`/frames/${frameId}/snapshots/${item.id}`, { method: "DELETE" }))}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="snap-toolbar">
        <h2>History</h2>
        <button
          type="button"
          data-testid="history-undo"
          disabled={busy || !payload?.can_undo}
          onClick={() => void run(() => api(`/frames/${frameId}/history/undo`, { method: "POST", body: "{}" }), true)}
        >
          Undo
        </button>
        <button
          type="button"
          data-testid="history-redo"
          disabled={busy || !payload?.can_redo}
          onClick={() => void run(() => api(`/frames/${frameId}/history/redo`, { method: "POST", body: "{}" }), true)}
        >
          Redo
        </button>
      </div>
      <ol className="snap-history" data-testid="history-timeline">
        {[...(payload?.history || [])].reverse().map((item) => (
          <li key={item.id} className="snap-history-item" data-current={item.current ? "true" : "false"} data-testid="history-item">
            <div>
              <span className="snap-history-label">{item.label}</span>
              <span className="snap-meta">{stamp(item.at)}</span>
              {item.deltas.length > 0 && <span className="snap-deltas">{item.deltas.join(" · ")}</span>}
            </div>
            <div className="snap-actions">
              <button
                type="button"
                data-testid={`history-restore-${item.id}`}
                disabled={busy || item.current}
                onClick={() =>
                  void run(
                    () => api(`/frames/${frameId}/history/${item.id}/restore`, { method: "POST", body: "{}" }),
                    true,
                  )
                }
              >
                Restore
              </button>
            </div>
          </li>
        ))}
      </ol>
      <ShootAuditModal shootId={shootId} open={auditOpen} onClose={() => setAuditOpen(false)} />
    </section>
  )
}
