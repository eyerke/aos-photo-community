import { useEffect, useRef, useState } from "react"
import { FolderOpen, CircleCheck, LockKeyhole, Images, Flag, Sparkles } from "lucide-react"
import { useNavigate, useSearchParams } from "react-router-dom"

import { Button } from "../components/ui/button.tsx"
import { copy } from "../copy.ts"
import { api, waitJob, type Job, type PresetInfo } from "../lib/api.ts"
import { formatInt } from "../lib/format.ts"
import { useStatusBar } from "../status.ts"

type Inspect = { count: number; suffix: string; cameras: string[] }

export function ImportPage() {
  const navigate = useNavigate()
  const { setText } = useStatusBar()
  const [path, setPath] = useState("")
  const [name, setName] = useState("")
  const [preset, setPreset] = useState("ey")
  const [looks, setLooks] = useState<PresetInfo[]>([])
  const [params] = useSearchParams()
  const [choose, setChoose] = useState(false)
  const [workflow, setWorkflow] = useState("cull")
  const destination = workflow === "edit" ? "edit?review=1" : "cull"
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])
  const [imported, setImported] = useState("")
  useEffect(() => {
    if (params.get("sample") === "1") void loadSample()
  }, [params])
  const [inspection, setInspection] = useState<{ path: string; row: Inspect | null } | null>(null)
  const folderPath = path.trim()
  const inspected = inspection?.path === folderPath
  const inspect = inspected ? inspection.row : null
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [skipped, setSkipped] = useState<string[]>([])
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setText(busy ? `${copy["L-ING-01"]} ${job?.message || ""}`.trim() : "Ready to import")
    return () => setText("")
  }, [busy, job, setText])

  useEffect(() => {
    void api<{ presets: PresetInfo[] }>("/presets")
      .then((payload) => {
        const active = payload.presets.filter((item) => item.status === "active")
        const unique = new Map<string, PresetInfo>()
        for (const item of active) unique.set(item.id, item)
        setLooks([...unique.values()])
      })
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    if (!folderPath) return
    const controller = new AbortController()
    const timer = window.setTimeout(
      () =>
        api<Inspect>(`/import/inspect?path=${encodeURIComponent(folderPath)}`, {signal: controller.signal})
          .then((row) => {
            if (!controller.signal.aborted) setInspection({path: folderPath, row})
          })
          .catch(() => {
            if (!controller.signal.aborted) setInspection({path: folderPath, row: null})
          }),
      300,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [folderPath])

  async function loadSample() {
    setError("")
    const sample = await api<{ path: string; name: string }>("/fixtures/sample-shoot").catch(() => null)
    if (!sample) return setError("Sample photos unavailable. Choose your own folder.")
    setPath(sample.path)
    setName(sample.name)
  }

  async function browse() {
    setChoose(true)
    setError("")
    try {
      const folder = await api<{ path: string | null }>("/import/choose-folder", { method: "POST" })
      if (folder.path) {
        setPath(folder.path)
        setName("")
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Paste a folder path to continue.")
    } finally {
      setChoose(false)
    }
  }

  async function start() {
    setError(null)
    setSkipped([])
    setBusy(true)
    setJob(null)
    const request = new AbortController()
    pending.current = request
    try {
      const created = await api<{ job_id: string }>("/shoots", {
        method: "POST",
        body: JSON.stringify({ path: path.trim(), name: name.trim() || undefined, preset, workflow }),
      })
      const done = await waitJob(created.job_id, setJob, request.signal)
      if (request.signal.aborted) return
      const result = done.result as { shoot_id: string; skipped?: string[] }
      setImported(result.shoot_id)
      if (result.skipped?.length) {
        setSkipped(result.skipped)
        return
      }
      navigate(`/shoots/${result.shoot_id}/${destination}`)
    } catch (err) {
      if (request.signal.aborted) return
      setError(err instanceof Error ? err.message : "Import didn't complete. Files already imported are kept.")
    } finally {
      setBusy(false)
    }
  }

  const progress = job ? Math.round((job.progress || 0) * 100) : 0
  const detected = inspect
    ? `${formatInt(inspect.count)} ${inspect.suffix}${inspect.cameras.length ? ` · ${inspect.cameras.join(" + ")}` : ""}`
    : ""

  return (
    <div className="studio-import">
      <div className="import-heading">
        <h1>Import photos</h1>
        <p className="mt-2 text-[var(--muted)]">Choose a folder of RAW files or JPEGs. Mixed folders import RAW files only.</p>
      </div>
      <fieldset disabled={busy || choose || !!imported} className="space-y-5">
        <div>
          <div className="mb-2 flex items-center justify-between">
            <label htmlFor="path">Photo folder</label>
            <button className="text-[var(--accent-tint)]" data-testid="use-sample" onClick={() => void loadSample()}>
              Try sample shoot
            </button>
          </div>
          <div className="flex items-center gap-2">
            <input
              id="path"
              data-testid="import-path"
              placeholder="Paste a folder path"
              className="studio-input min-w-0 flex-1"
              value={path}
              onChange={(e) => {
                setPath(e.target.value)
                setError("")
              }}
            />
            <Button onClick={() => void browse()}>
              <FolderOpen size={16} />
              {choose ? "Choosing…" : "Browse"}
            </Button>
          </div>
          <div role="status" className="folder-feedback">
            {folderPath && !busy && (inspect?.count ? <><CircleCheck size={14} /> {detected}</> :
              inspected ? <span className="text-[var(--warn)]">{inspect ? "No RAW files or JPEGs found in this folder." : "Can’t read this folder. Check the path or use Browse."}</span>
                : <span className="text-[var(--muted)]">Checking folder…</span>)}
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <label>
            Shoot name
            <input
              className="studio-input mt-2 w-full"
              placeholder={path.split("/").filter(Boolean).pop() || "Folder name"}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            Preset
            <select className="studio-input mt-2 w-full" value={preset} onChange={(e) => setPreset(e.target.value)}>
              {!looks.length && <option value="ey">Starter Profile</option>}
              {looks.map((item) => (
                <option data-testid={`import-preset-${item.id}`} key={item.id} value={item.id}>
                  {item.display_name || item.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div role="radiogroup" aria-label="Workflow">
          <p className="mb-2">Workflow</p>
          <div className="import-options">
            {(
              [
                ["import", Images, "Import", "Organize only"],
                ["cull", Flag, "Cull", "Suggest picks"],
                ["edit", Sparkles, "Cull & edit", "Review AI edits"],
              ] as const
            ).map(([id, Icon, title, caption]) => (
              <label key={id}>
                <input
                  className="sr-only"
                  type="radio"
                  name="workflow"
                  data-testid={"workflow-" + id}
                  checked={workflow === id}
                  onChange={() => setWorkflow(id)}
                />
                <Icon size={17} strokeWidth={1.7} />
                <strong>{title}</strong>
                <span>{caption}</span>
              </label>
            ))}
          </div>
        </div>
      </fieldset>
      {busy && (
        <div className="mt-6" role="status">
          <div className="mb-2 flex justify-between gap-4 text-xs">
            <span>{job?.message || "Waiting to start…"}</span>
            <span className="tabular-nums">{progress}%</span>
          </div>
          <progress className="import-meter" value={progress} max={100} aria-label="Shoot progress" />
        </div>
      )}
      {error && (
        <p className="text-[13px] text-[var(--bad)]" role="alert">
          {error}
        </p>
      )}
      {skipped.length > 0 && (
        <p className="text-[13px] text-[var(--warn)]">
          {skipped.length} {copy["E-ING-02"]}
        </p>
      )}
      <div className="mt-6 flex flex-wrap items-center justify-end gap-3 border-t border-[var(--line)] pt-5">
        <span className="mr-auto flex items-center gap-2 text-xs text-[var(--muted)]">
          <LockKeyhole size={14} />
          Originals stay local
        </span>
        {busy ? (
          <Button data-testid="background-import" onClick={() => navigate("/shoots")}>
            Continue in background
          </Button>
        ) : imported ? (
          <Button variant="primary" onClick={() => navigate(`/shoots/${imported}/${destination}`)}>
            Open shoot
          </Button>
        ) : (
          <>
            <Button disabled={busy} variant="ghost" onClick={() => navigate("/shoots")}>
              Cancel
            </Button>
            <Button
              data-testid="start-import"
              variant="primary"
              disabled={!path.trim() || busy || choose || !inspect?.count}
              onClick={() => void start()}
            >
              {workflow === "edit" ? "Import, cull & edit" : workflow === "cull" ? "Import & cull" : "Import"}
            </Button>
          </>
        )}
      </div>
    </div>
  )
}
