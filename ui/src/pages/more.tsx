import { ProvidersTab } from "../components/PhotoCritique.tsx"
import { useCallback, useEffect, useState, type ReactNode } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"

import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { Button } from "../components/ui/button.tsx"
import { Input } from "../components/ui/input.tsx"
import { copy } from "../copy.ts"
import { api, previewUrl, type Shoot, type Frame } from "../lib/api.ts"
import { ExportPresetsSection } from "./export-dialog.tsx"
import { formatBytes } from "../lib/format.ts"

type LightingGroup = {
  id: string
  kind: string
  count: number
  frames: { id: string; filename?: string; width?: number | null; height?: number | null }[]
  exposure_spread: number
  temperature_spread: number
  tint_spread: number
}

type Consistency = {
  band_compliance_pct: number
  consistency_score: number
  cross_shoot_drift: number
  brightness_spread: number
  slider_spread: Record<string, number>
  outliers: string[]
  skin_note: string
  neutral_note: string
  empty?: string
  can_undo?: boolean
  groups?: LightingGroup[]
  d01: { status: string; formula: string; note: string }
}

export function ConsistencyPage() {
  const { shootId = "" } = useParams()
  const [report, setReport] = useState<Consistency | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [exposureBlend, setExposureBlend] = useState(55)
  const [wbBlend, setWbBlend] = useState(55)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api<Consistency>(`/shoots/${shootId}/consistency`)
      .then(setReport)
      .catch(() => setError(copy["E-CON-01"]))
  }, [shootId])

  useEffect(load, [load])

  async function matchGroup(groupId: string, referenceId?: string) {
    setBusy(true)
    setError(null)
    try {
      const result = await api<{ count: number }>(`/shoots/${shootId}/lighting-groups/${encodeURIComponent(groupId)}/match`, {
        method: "POST",
        body: JSON.stringify({ reference_id: referenceId }),
      })
      setNotice(result.count ? `Matched lighting on ${result.count} photo${result.count === 1 ? "" : "s"}.` : "This group already matches.")
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-CON-01"])
    } finally {
      setBusy(false)
    }
  }

  async function smoothGroup(groupId: string) {
    setBusy(true)
    setError(null)
    try {
      const result = await api<{ count: number }>(`/shoots/${shootId}/lighting-groups/${encodeURIComponent(groupId)}/smooth`, {
        method: "POST",
        body: JSON.stringify({ exposure: exposureBlend / 100, white_balance: wbBlend / 100 }),
      })
      setNotice(result.count ? `Smoothed ${result.count} photo${result.count === 1 ? "" : "s"} in this lighting group.` : "This group has one photo.")
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-CON-01"])
    } finally {
      setBusy(false)
    }
  }

  async function undoGroup() {
    setBusy(true)
    setError(null)
    try {
      const result = await api<{ restored: number }>(`/shoots/${shootId}/lighting-groups/undo`, { method: "POST" })
      setNotice(result.restored ? "Lighting-group sliders restored." : "Nothing to undo.")
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-CON-01"])
    } finally {
      setBusy(false)
    }
  }

  if (error && !report) return <p className="p-6 text-[var(--bad)]">{error}</p>
  if (!report) return <div className="m-6 h-40 animate-pulse rounded bg-[var(--raised)]" />
  if (report.empty) return <p className="p-6" data-testid="consistency-empty">{copy["EM-CON-01"]}</p>

  const comparable = report.groups?.some(group=>group.count>1)
  const spread = report.slider_spread || {}
  const bars: [string,number][] = Object.entries(spread).map(([key,v])=>[key.replace("2012",""),v])
  const wbRows: [string, number][] = [
    ["Temperature", spread.Temperature ?? 0],
    ["Tint", spread.Tint ?? 0],
  ]
  return (
    <div className="mx-auto h-full max-w-5xl overflow-auto px-4 py-6 md:px-8" data-testid="consistency">
      <h1 className="text-2xl font-medium">Consistency</h1>
      <p className="mt-2 max-w-2xl text-[13px] text-[var(--muted)]">Review brightness and color across similar frames.</p>
      {error && <p className="mt-2 text-[13px] text-[var(--bad)]" role="alert">{error}</p>}
      {notice && <p className="mt-2 text-[13px] text-[var(--warn)]" data-testid="consistency-notice">{notice}</p>}
      <div className="mt-5 grid gap-3 sm:grid-cols-3">
        <Metric label="In range" value={`${report.band_compliance_pct.toFixed(1)}%`} />
        <Metric label="Drift from style" value={`${report.cross_shoot_drift.toFixed(2)} EV`} />
        <Metric label="Consistency" value={!comparable || report.consistency_score == null ? "—" : String(report.consistency_score)} hint={comparable ? "Out of 100" : "No shared lighting groups"} testId="d01-score" />
      </div>
      <section className="mt-8" data-testid="lighting-groups">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-[15px] font-medium">Lighting groups</h2>
            <p className="mt-1 text-[12px] text-[var(--muted)]">{comparable ? "Match the first photo or smooth differences across the group." : "Each photo is in its own group. Select one to edit it."}</p>
          </div>
          {report.can_undo && <Button size="sm" data-testid="lighting-undo" disabled={busy || !report.can_undo} onClick={() => void undoGroup()}>
            Undo
          </Button>}
        </div>
        {report.groups?.some(g=>g.count>1) && <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className="block text-[12px] text-[var(--muted)]">
            <span className="flex justify-between"><span>Exposure smoothing</span><span className="num">{exposureBlend}%</span></span>
            <input data-testid="exposure-smooth" className="mt-1 w-full" type="range" min={0} max={100} value={exposureBlend} onChange={(event) => setExposureBlend(Number(event.target.value))} />
          </label>
          <label className="block text-[12px] text-[var(--muted)]">
            <span className="flex justify-between"><span>White balance smoothing</span><span className="num">{wbBlend}%</span></span>
            <input data-testid="wb-smooth" className="mt-1 w-full" type="range" min={0} max={100} value={wbBlend} onChange={(event) => setWbBlend(Number(event.target.value))} />
          </label>
        </div>}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(report.groups || []).map((group) => (
            <article key={group.id} className="rounded-lg border border-[var(--line)] p-3" data-testid="lighting-group">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="text-[13px] font-medium">{group.kind === "burst" ? "Burst" : "Scene"} {group.id}</h3>
                <p className="num text-[11px] text-[var(--faint)]">
                  {group.count === 1 ? "1 photo" : `${group.count} photos · ${group.exposure_spread} EV · ${group.temperature_spread} K`}
                </p>
              </div>
              <div className="mt-3 flex gap-2 overflow-x-auto pb-1" data-testid="lighting-strip">
                {group.frames.map((frame) => (
                  <Link to={`/shoots/${shootId}/edit/${frame.id}`} key={frame.id} className="w-32 shrink-0" data-testid="lighting-thumb">
                    <PhotoThumb src={previewUrl(frame.id)} alt="" />
                    <p className="mt-1 truncate text-[10px] text-[var(--faint)]">{frame.filename}</p>
                  </Link>
                ))}
              </div>
              {group.count>1 && <div className="mt-3 flex flex-wrap gap-1.5">
                <Button size="sm" data-testid="match-lighting" disabled={busy || group.count < 2} onClick={() => void matchGroup(group.id, group.frames[0]?.id)}>
                  Match first photo
                </Button>
                <Button size="sm" data-testid="apply-lighting" disabled={busy || group.count < 2} onClick={() => void smoothGroup(group.id)}>
                  Smooth group
                </Button>
              </div>}
            </article>
          ))}
        </div>
      </section>
      {report.outliers.length > 0 && <section className="my-6">
        <h2 className="mb-3 text-sm">Outside your style range · {report.outliers.length}</h2>
        <div className="flex gap-2 overflow-x-auto">{report.outliers.map(id=><Link className="w-32 shrink-0" key={id} to={`/shoots/${shootId}/edit/${id}`}>
          <PhotoThumb src={previewUrl(id)} alt="Review in Edit"/>
        </Link>)}</div>
      </section>}
      <details className="studio-disclosure mt-8"><summary>Detailed measurements</summary>
      <div className="mt-6 grid gap-4 md:grid-cols-2" data-testid="consistency-charts">
        <Chart
          title="White balance spread"
          rows={wbRows}
          note={`${report.neutral_note} Based on your white balance settings.`}
        />
        <div className="rounded-lg border border-[var(--line)] p-4" data-testid="chart-skin">
          <h2 className="text-[13px] font-medium">Skin tone spread</h2>
          <p className="mt-3 text-[13px] text-[var(--muted)]">{report.skin_note}</p>
        </div>
        <Chart
          title="Brightness spread"
          rows={[["Exposure", report.brightness_spread]]}
          note="Standard deviation of Exposure, in stops."
        />
        <Chart title="Slider spread" rows={bars} />
      </div>
      </details>
    </div>
  )
}

function Metric({ label, value, hint, testId }: { label: string; value: string; hint?: string; testId?: string }) {
  return (
    <div className="rounded-lg border border-[var(--line)] bg-[var(--card)] p-4" data-testid={testId}>
      <div className="text-[11px] uppercase tracking-[0.14em] text-[var(--faint)]">{label}</div>
      <div className="num mt-1 text-2xl">{value}</div>
      {hint && <div className="text-[11px] text-[var(--faint)]">{hint}</div>}
    </div>
  )
}

function Chart({ title, rows, note }: { title: string; rows: [string, number][]; note?: string }) {
  const max = Math.max(1, ...rows.map(([, value]) => value))
  return (
    <div className="rounded-lg border border-[var(--line)] p-4" data-testid={`chart-${title.toLowerCase().replace(/\s+/g, "-")}`}>
      <h2 className="text-[13px] font-medium">{title}</h2>
      {note && <p className="mt-2 text-[12px] text-[var(--muted)]">{note}</p>}
      <div className="mt-3 space-y-2">
        {rows.map(([name, value]) => (
          <div key={name}>
            <div className="flex justify-between text-[12px] text-[var(--muted)]">
              <span>{name}</span>
              <span className="num">{value}</span>
            </div>
            <div className="mt-1 h-1.5 rounded bg-[var(--line)]">
              <div className="h-full rounded bg-[var(--accent)]" style={{ width: `${(value / max) * 100}%` }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

type Preset = {
  id: string
  name: string
  display_name: string
  version: string
  grade: string
  process_version_pin: string
  status: string
  synthetic_head?: boolean
  starter?: boolean
  custom?: boolean
  training?: { frames?: number; shoots?: number; note?: string }
  validation?: { note?: string; per_slider_mae?: Record<string, number> }
  used_on_shoots?: string[]
  bodies?: string[]
  base_preset?: Record<string, unknown>
}

const STARTER_ORDER = ["clean-editorial", "warm-film", "true-to-life-wedding", "crisp-monochrome"]

type PersonalStyle = {
  active: string
  shipped_version?: string | null
  personal_ready: boolean
  personal_version?: string | null
  min_frames: number
  note: string
}

export function StylesPage() {
  const navigate = useNavigate()
  const [cover, setCover] = useState("")
  const [examples, setExamples] = useState<{id: string; name: string}[]>([])
  const [presets, setPresets] = useState<Preset[] | null>(null)
  const [profile, setProfile] = useState<PersonalStyle | null>(null)
  const [customName, setCustomName] = useState("My look")
  const [folder, setFolder] = useState("")
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  function load() {
    void api<{shoots:Shoot[]}>("/shoots").then(async ({shoots}) => {
      const options = shoots.flatMap(s => s.cover_id ? [{id: s.cover_id, name: s.name}] : [])
      setExamples(options)
      const last = sessionStorage.getItem("aos-active-frame")
      if (last) {
        const frame = await api<Frame>("/frames/"+last).catch(()=>null)
        if (frame && !frame.preview_only) {
          setExamples([{id:frame.id, name:frame.filename}, ...options.filter(o=>o.id!==frame.id)])
          setCover(current=>current || frame.id)
          return
        }
      }
      setCover(current => current || options[0]?.id || "")
    }).catch(()=>undefined)
    void api<{ presets: Preset[] }>("/presets").then((payload) => setPresets(payload.presets))
    void api<PersonalStyle>("/personal-style").then(setProfile).catch(() => undefined)
  }
  useEffect(load, [])

  const active = (presets || []).filter((preset) => preset.status === "active")
  const starters = STARTER_ORDER.map((id) => active.find((preset) => preset.id === id)).filter((preset): preset is Preset => Boolean(preset))
  const custom = active.filter((preset) => preset.custom || (!preset.starter && !STARTER_ORDER.includes(preset.id) && preset.id !== "ey" && preset.id !== "natural"))
  const builtin = active.filter((preset) => preset.id === "ey" || preset.id === "natural")

  async function saveCustom() {
    setBusy(true)
    setError(null)
    try {
      const detail = await api<Frame & { prediction: { sliders?: { name: string; value: number }[] } | null }>(`/frames/${cover}`)
      const sliders: Record<string, number> = {}
      for (const row of detail.prediction?.sliders || []) sliders[row.name] = row.value
      if (!Object.keys(sliders).length) throw new Error("Edit this frame first to save its adjustments.")
      const saved = await api<Preset>("/presets/custom", { method: "POST", body: JSON.stringify({ name: customName, sliders, source_id: "ey" }) })
      setMessage(`Saved ${saved.display_name} on this Mac.`)
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save that preset.")
    } finally {
      setBusy(false)
    }
  }

  async function exportJson(preset: Preset) {
    setError(null)
    try {
      const payload = await api<Preset>(`/presets/${preset.id}/json`)
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" })
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = `${preset.id}.json`
      link.click()
      URL.revokeObjectURL(url)
      setMessage(`Exported ${preset.display_name} as JSON. The file stays on this Mac.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not export that preset.")
    }
  }

  async function importJson(file: File) {
    setError(null)
    try {
      const parsed = JSON.parse(await file.text()) as Preset
      const saved = await api<Preset>("/presets/import-json", { method: "POST", body: JSON.stringify({ preset: parsed }) })
      setMessage(`Imported ${saved.display_name}.`)
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "This preset file is damaged.")
    }
  }

  async function removeCustom(preset: Preset) {
    setError(null)
    try {
      await api(`/presets/${preset.id}`, { method: "DELETE" })
      setMessage(`Deleted ${preset.display_name}.`)
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete that preset.")
    }
  }

  async function trainProfile() {
    setBusy(true)
    setError(null)
    try {
      const created = await api<{ job_id: string }>("/personal-style/train", { method: "POST", body: JSON.stringify({ path: folder }) })
      for (let i = 0; i < 180; i += 1) {
        const job = await api<{ status: string; error?: string | null }>(`/jobs/${created.job_id}`)
        if (job.status === "done") break
        if (job.status === "error") throw new Error(job.error || "Training did not finish.")
        await new Promise((resolve) => setTimeout(resolve, 400))
      }
      setMessage("Personal profile trained on this Mac.")
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Training needs raw files with Lightroom .xmp sidecars.")
    } finally {
      setBusy(false)
    }
  }

  async function switchProfile(source: "shipped" | "personal") {
    setError(null)
    try {
      const next = await api<PersonalStyle>("/personal-style/activate", { method: "POST", body: JSON.stringify({ source }) })
      setProfile(next)
      setMessage(source === "personal" ? "Using the personal profile on this Mac." : "Using the shipped profile.")
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not switch profiles.")
    }
  }

  return (
    <div className="mx-auto h-full max-w-4xl overflow-auto px-4 py-6 md:px-8" data-testid="presets-page">
      <div className="flex items-end justify-between gap-3">
        <h1 className="text-[28px] font-semibold leading-9">Presets</h1>
        {examples.length > 1 && <label className="ml-auto flex items-center gap-2 text-xs text-[var(--muted)]">
          Preview on
          <select className="studio-input max-w-[min(46vw,240px)]" value={cover} onChange={e=>setCover(e.target.value)}>
            {examples.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>}
        <Button onClick={() => navigate("/onboarding")}>Create a style</Button>
      </div>
      <p className="mt-2 max-w-2xl text-[13px] text-[var(--muted)]">{cover ? "Base looks on your photo, before AI adjustments." : "Choose a starting look or train a style from your own edits."}</p>
      {error && <p className="mt-3 text-[13px] text-[var(--bad)]" role="alert">{error}</p>}
      {message && <p className="mt-3 text-[13px] text-[var(--good)]" data-testid="preset-page-message">{message}</p>}
      {active.length === 0 && presets && <p className="mt-6">{copy["EM-PRS-01"]}</p>}
      <div className="mt-6 grid grid-cols-2 gap-x-4 gap-y-6 md:grid-cols-3" data-testid="starter-presets">
        {[...starters,...builtin].map(preset=><button key={preset.id} data-testid="style-card" data-starter={preset.id}
          className="min-w-0 text-left text-[13px] font-medium hover:text-[var(--accent-tint)]"
          onClick={()=>navigate(`/styles/${preset.id}`)}>
          {cover && <PhotoThumb className="look-cover" src={`/engine/frames/${cover}/looks/${preset.id}?v=${preset.version}`}/>}
          <span className="block truncate rounded-md py-2">{preset.display_name}</span>
        </button>)}
      </div>
      <details className="studio-disclosure mt-7"><summary>Custom presets {custom.length ? "· "+custom.length : ""}</summary>
      <section className="mt-8" data-testid="custom-presets">
        <h2 className="text-[13px] font-medium">Custom presets</h2>
        <p className="mt-1 text-[12px] text-[var(--muted)]">Save the adjustments on the preview photo, or import a preset.</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Input data-testid="custom-look-name" value={customName} onChange={(event) => setCustomName(event.target.value)} />
          <Button data-testid="save-custom-preset" disabled={busy || !cover || !customName.trim()} onClick={() => void saveCustom()}>
            Save from current frame
          </Button>
          <label className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-[var(--line)] px-3 text-[12px]">
            Import JSON
            <input
              data-testid="import-preset-json"
              className="sr-only"
              type="file"
              accept="application/json,.json"
              onChange={(event) => {
                const file = event.target.files?.[0]
                if (file) void importJson(file)
                event.currentTarget.value = ""
              }}
            />
          </label>
        </div>
        <ul className="mt-3 space-y-2">
          {custom.map((preset) => (
            <li key={preset.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--line)] px-3 py-2" data-testid="custom-preset-row">
              <button className="text-left text-[13px]" onClick={() => navigate(`/styles/${preset.id}`)}>{preset.display_name}</button>
              <span className="flex gap-2">
                <Button size="sm" data-testid="export-preset-json" onClick={() => void exportJson(preset)}>Export JSON</Button>
                <Button size="sm" data-testid="delete-custom-preset" onClick={() => void removeCustom(preset)}>Delete</Button>
              </span>
            </li>
          ))}
        </ul>
      </section>
      </details>
      <details className="studio-disclosure"><summary>Personal AI profile</summary>
      <section className="mt-3" data-testid="personal-ai-profile">
        <h2 className="text-[15px] font-medium">Train on this device</h2>
        <p className="mt-2 text-[13px] leading-relaxed text-[var(--muted)]">{profile?.note || "Training reads raw files and Lightroom .xmp sidecars on this Mac. Nothing is uploaded."}</p>
        <p className="mt-2 text-[12px] text-[var(--faint)]">Need at least {profile?.min_frames ?? 8} edited raws. Each raw needs a sibling .xmp with Exposure or Temperature.</p>
        <p className="mt-2 text-[12px] text-[var(--muted)]" data-testid="personal-profile-status">
          Active profile: {profile?.active === "personal" ? "Personal" : "Shipped"}
          {profile?.personal_ready ? " · personal profile is ready" : " · personal profile is not trained yet"}
        </p>
        <Input className="mt-3" data-testid="personal-style-path" value={folder} placeholder="Folder of raws and .xmp sidecars" onChange={(event) => setFolder(event.target.value)} />
        <div className="mt-3 flex flex-wrap gap-2">
          <Button data-testid="train-personal-profile" disabled={busy || !folder.trim()} onClick={() => void trainProfile()}>
            {busy ? "Training…" : "Train on this Mac"}
          </Button>
          <Button data-testid="use-shipped-profile" variant={profile?.active !== "personal" ? "primary" : "outline"} onClick={() => void switchProfile("shipped")}>
            Use shipped profile
          </Button>
          <Button data-testid="use-personal-profile" variant={profile?.active === "personal" ? "primary" : "outline"} disabled={!profile?.personal_ready} onClick={() => void switchProfile("personal")}>
            Use personal profile
          </Button>
        </div>
      </section>
      </details>
      <details className="studio-disclosure"><summary>Export presets</summary><ExportPresetsSection /></details>
    </div>
  )
}

export function StyleDetailPage() {
  const { presetId = "" } = useParams()
  const [preset, setPreset] = useState<Preset | null>(null)
  const [versions, setVersions] = useState<Preset[]>([])
  const [sheet, setSheet] = useState<"export" | "import" | "duplicate" | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [importPath, setImportPath] = useState("")
  const [dupName, setDupName] = useState("SP Film")

  function load() {
    void api<Preset>(`/presets/${presetId}`).then(setPreset)
    void api<{ versions: Preset[] }>(`/presets/${presetId}/versions`).then((payload) => setVersions(payload.versions))
  }
  useEffect(load, [presetId])
  if (!preset) return <div className="m-6 h-40 animate-pulse rounded bg-[var(--raised)]" />
  const base = preset.base_preset || {}
  const sliderNames = ["Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Blacks2012", "Texture", "Clarity2012", "Vibrance", "Saturation"]
  return (
    <div className="mx-auto max-w-3xl px-4 py-6 md:px-8" data-testid="preset-detail">
      <h1 className="text-[28px] font-semibold leading-9">{preset.display_name}</h1>
      <p className="mt-1 text-[13px] text-[var(--muted)]">
        Version {preset.version} · {preset.used_on_shoots?.length || 0} shoots
      </p>
      <details className="studio-disclosure mt-4"><summary>Training & validation</summary>
      {preset.training?.note && <p className="mt-4 text-[13px] leading-relaxed text-[var(--muted)]">{preset.training.note}</p>}
      {preset.validation?.note && <p className="mt-2 text-[13px] leading-relaxed text-[var(--muted)]">{preset.validation.note}</p>}
      {!preset.training?.note && !preset.validation?.note && <p>No training or validation notes.</p>}</details>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button data-testid="duplicate-style" onClick={() => setSheet("duplicate")}>
          Duplicate…
        </Button>
        <Button data-testid="export-style" onClick={() => setSheet("export")}>
          Export…
        </Button>
        <Button data-testid="import-style" onClick={() => setSheet("import")}>
          Import…
        </Button>
      </div>
      {message && <p className="mt-3 text-[13px] text-[var(--good)]" data-testid="preset-message">{message}</p>}
      <h2 className="mt-6 text-[13px] font-medium">Versions</h2>
      <ul className="mt-2 divide-y divide-[var(--line)] text-[13px]" data-testid="version-list">
        {versions.map((item) => (
          <li key={item.version} className="flex items-center justify-between py-2">
            <span>
              {item.name} {item.version} · {item.status}
            </span>
            {item.status !== "active" && (
              <Button
                size="sm"
                onClick={() => {
                  void api(`/presets/${preset.id}/rollback`, { method: "POST", body: JSON.stringify({ version: item.version }) }).then(() => {
                    setMessage(`Switched to ${item.name} ${item.version}.`)
                    load()
                  })
                }}
              >
                Use this version
              </Button>
            )}
          </li>
        ))}
      </ul>
      <h2 className="mt-6 text-[13px] font-medium">Base sliders</h2>
      <dl className="mt-2 divide-y divide-[var(--line)] text-[13px]" data-testid="base-sliders">
        {sliderNames.map((name) => (
          <div key={name} className="flex justify-between py-1.5">
            <dt className="text-[var(--muted)]">{name === "Exposure2012" ? "Exposure" : name.replace("2012", "")}</dt>
            <dd className="num">{base[name] == null ? "—" : String(base[name])}</dd>
          </div>
        ))}
      </dl>
      {sheet === "export" && (
        <Sheet title="Export…" onClose={() => setSheet(null)}>
          <p className="text-[13px] text-[var(--muted)]">Save this style and a Lightroom preset to your local export folder.</p>
          <Button
            className="mt-3"
            variant="primary"
            onClick={() => {
              void api<{ path: string }>(`/presets/${preset.id}/export`, { method: "POST" }).then((result) => {
                setMessage(`Exported to ${result.path}`)
                setSheet(null)
              })
            }}
          >
            Export…
          </Button>
        </Sheet>
      )}
      {sheet === "import" && (
        <Sheet title="Import…" onClose={() => setSheet(null)}>
          <p className="text-[13px] text-[var(--muted)]">Verifying signature, schema, model, and camera bodies.</p>
          <Input className="mt-2" data-testid="import-style-path" value={importPath} placeholder="Folder with manifest.json" onChange={(event) => setImportPath(event.target.value)} />
          <Button
            className="mt-3"
            variant="primary"
            onClick={() => {
              void api(`/presets/import`, { method: "POST", body: JSON.stringify({ path: importPath }) })
                .then(() => {
                  setMessage("Imported.")
                  setSheet(null)
                })
                .catch((err: Error) => setMessage(err.message || "This style file is damaged or wasn't signed."))
            }}
          >
            Import…
          </Button>
        </Sheet>
      )}
      {sheet === "duplicate" && (
        <Sheet title="Duplicate…" onClose={() => setSheet(null)}>
          <p className="text-[13px] text-[var(--muted)]">Creates a variant that keeps the parent version.</p>
          <label className="mt-2 block text-[12px] text-[var(--faint)]">
            Name
            <Input className="mt-1" value={dupName} onChange={(event) => setDupName(event.target.value)} />
          </label>
          <p className="mt-2 text-[12px] text-[var(--muted)]">Parent {preset.name} {preset.version}</p>
          <p className="text-[12px] text-[var(--muted)]">Version 1.0.0</p>
          <Button
            className="mt-3"
            variant="primary"
            data-testid="confirm-duplicate"
            onClick={() => {
              const id = dupName.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `${preset.id}-copy`
              void api(`/presets/${preset.id}/duplicate`, { method: "POST", body: JSON.stringify({ id, name: dupName }) }).then(() => {
                setMessage(`Duplicated as ${id}@1.0.0.`)
                setSheet(null)
              })
            }}
          >
            Duplicate…
          </Button>
        </Sheet>
      )}
    </div>
  )
}

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-30 flex items-center justify-center bg-black/40 px-4" role="dialog">
      <div className="w-full max-w-md rounded-xl border border-[var(--line-strong)] bg-[var(--panel)] p-6">
        <h2 className="text-[16px] font-semibold">{title}</h2>
        <div className="mt-3">{children}</div>
        <Button className="mt-4" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </div>
  )
}

export function SettingsPage() {
  const [tab, setTab] = useState<"General" | "Storage" | "Privacy" | "Providers" | "About">("General")
  const [info, setInfo] = useState<{ data_location: string; preview_cache_bytes: number; free_bytes?: number; linear_cache_bytes?: number; app: string; engine: string; models: { id: string; version: string }[]; pairing_target: number; blinkfix_enabled?: boolean } | null>(null)
  const [confirm, setConfirm] = useState<"linear" | "all" | null>(null)
  const [clearing, setClearing] = useState(false)
  const [storageError, setStorageError] = useState("")
  const [cleared, setCleared] = useState<string | null>(null)

  useEffect(() => {
    void api<typeof info>("/settings").then(setInfo)
  }, [])

  const tabs = ["General", "Storage", "Privacy", "Providers", "About"] as const
  return (
    <div className="mx-auto max-w-3xl px-4 py-6 md:px-8">
      <h1 className="text-[28px] font-semibold leading-9">Settings & Privacy</h1>
      <div className="mt-4 flex flex-wrap gap-1 border-b border-[var(--line)]">
        {tabs.map((item) => (
          <button key={item} className={`px-3 py-2 text-[13px] ${tab === item ? "border-b-2 border-[var(--accent)] text-[var(--ink)]" : "text-[var(--muted)]"}`} onClick={() => setTab(item)}>
            {item}
          </button>
        ))}
      </div>
      {tab === "General" && (
        <div className="mt-4 max-w-xl space-y-2 text-[13px] text-[var(--muted)]">
          <h2 className="text-[15px] font-medium text-[var(--ink)]">Editing</h2>
          <p>Import, culling and editing run locally. Export photos as JPEG or TIFF, or save XMP sidecars for Lightroom.</p>
          <label className="mt-4 flex items-center gap-2 text-[var(--ink)]">
            <input
              data-testid="blinkfix-enabled"
              type="checkbox"
              checked={Boolean(info?.blinkfix_enabled)}
              onChange={(event) => {
                const enabled = event.target.checked
                void api("/settings", { method: "PUT", body: JSON.stringify({ blinkfix_enabled: enabled }) }).then(() => {
                  setInfo((current) => (current ? { ...current, blinkfix_enabled: enabled } : current))
                })
              }}
            />
            Fix Blink from burst
          </label>
          <p>Use open eyes from another photo in the burst. The original stays unchanged.</p>
        </div>
      )}
      {tab === "Storage" && info && (
        <div className="mt-4 space-y-3 text-[13px]">
          <div className="rounded-xl border border-[var(--line)] p-5">
            <h2 className="text-sm font-medium">Local storage</h2>
            <p className="num mt-2 text-2xl">{info.free_bytes == null ? "—" : formatBytes(info.free_bytes)} available</p>
            <p className="mt-1 break-all text-xs text-[var(--muted)]">{info.data_location}</p>
            <div className="my-5 flex h-1.5 overflow-hidden rounded-full bg-[var(--line)]" aria-hidden>
              <div className="bg-[var(--accent-tint)]" style={{width: (info.linear_cache_bytes ?? 0) * 100 / Math.max(1, info.preview_cache_bytes) + "%"}} />
            </div>
            <div className="flex justify-between gap-2"><span>RAW working files</span><span className="num">{formatBytes(info.linear_cache_bytes ?? 0)}</span></div>
            <div className="mt-2 flex justify-between gap-2"><span>Thumbnails and edit previews</span><span className="num">{formatBytes(Math.max(0, info.preview_cache_bytes - (info.linear_cache_bytes ?? 0)))}</span></div>
          </div>
          <p className="text-[var(--muted)]">Free up space without removing previews. AOS rebuilds working files when the originals are connected.</p>
          {!confirm ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={!info.linear_cache_bytes} onClick={() => setConfirm("linear")}>Clear working files</Button>
              <Button variant="ghost" onClick={() => setConfirm("all")}>Clear preview cache</Button>
            </div>
          ) : (
            <div className="rounded border border-[var(--line)] p-3">
              <p>{confirm === "linear"
                ? "Clear RAW working files? Your previews, edits, originals and exports stay in place."
                : "Clear all working files and previews? You may need to reconnect the originals to see photos again."}</p>
              <div className="mt-2 flex gap-2">
                <Button disabled={clearing} variant="danger" onClick={async () => {
                  setClearing(true)
                  setCleared(null)
                  setStorageError("")
                  try {
                    const result = await api<{ removed: number; freed_bytes: number }>(confirm === "linear" ? "/cache/clear?linear_only=true" : "/cache/clear", { method: "POST" })
                    setCleared(`Cleared ${formatBytes(result.freed_bytes)} from ${result.removed} files.`)
                    setConfirm(null)
                    setInfo(await api<typeof info>("/settings"))
                  } catch (err) {
                    setStorageError(err instanceof Error ? err.message : "Could not update storage.")
                  } finally {
                    setClearing(false)
                  }
                }}>{clearing ? "Clearing…" : "Clear"}</Button>
                <Button disabled={clearing} onClick={() => setConfirm(null)}>Cancel</Button>
              </div>
            </div>
          )}
          {storageError && <p role="alert" className="text-[var(--bad)]">{storageError}</p>}
          {cleared && <p role="status" className="text-[var(--good)]">{cleared}</p>}
        </div>
      )}
      {tab === "Privacy" && (
        <div className="mt-4 max-w-xl space-y-2" data-testid="privacy">
          <p className="text-[15px]">{copy["P-PRIV-01"]}</p>
          <p className="text-[13px] text-[var(--muted)]">{copy["P-PRIV-01b"]}</p>
        </div>
      )}
      {tab === "Providers" && <ProvidersTab />}
      {tab === "About" && info && (
        <dl className="mt-4 space-y-2 text-[13px]">
          <p className="pb-2 text-[var(--ink)]" data-testid="about-open-source">AOS Photo is open source.</p>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Version</dt><dd className="num">{info.app}</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Engine</dt><dd className="num">{info.engine}</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>License</dt><dd>MIT</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Platform</dt><dd>Mac, Apple Silicon</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Models</dt><dd className="num text-right">{info.models.map((model) => `${model.id} ${model.version}`).join(", ")}</dd></div>
          <div className="flex justify-between py-2"><dt>Pairing</dt><dd className="text-right">Target {(info.pairing_target * 100).toFixed(0)}%</dd></div>

        </dl>
      )}
    </div>
  )
}

type Inventory = {
  by_body: { body: string; count: number }[]
  by_lens: { lens: string; count: number }[]
  by_year: { year: string | number; count: number }[]
  by_process_version: { pv: string; count: number }[]
  edit_types: { hand: number; third_party_ai: number; untouched: number }
  shoots: number
  originals: { online: number; offline_smart_preview: number; missing: number }
  volumes: { name: string; status: string }[]
  pairing: { paired: number; edits: number; rate: number }
  pairing_below_target: boolean
}

const ONBOARD_STEPS = ["Connect catalogs", "Inventory", "Style discovery", "Choose look", "Prepare previews", "Train", "Save and test"]

export function OnboardingPage() {
  const [step, setStep] = useState(0)
  const [catalog, setCatalog] = useState("")
  const [extra, setExtra] = useState("")
  const [report, setReport] = useState<Inventory | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [styleName, setStyleName] = useState("SP")
  const [grade, setGrade] = useState<string | null>(null)
  const [trainNote, setTrainNote] = useState<string | null>(null)

  async function scan() {
    setError(null)
    try {
      const result = await api<Inventory>("/inventory", { method: "POST", body: JSON.stringify({ catalog }) })
      setReport(result)
      setStep(1)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["EM-CAT-01"])
    }
  }

  async function gradeCatalog() {
    setError(null)
    setTrainNote(null)
    try {
      const result = await api<{ grade: string; note: string; active_version_unchanged: boolean }>("/presets/train", {
        method: "POST",
        body: JSON.stringify({ catalog }),
      })
      setGrade(result.grade)
      setTrainNote(result.note)
      setStep(6)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-TRN-01"])
    }
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-6 md:px-8" data-testid="onboarding">
      <h1 className="text-[28px] font-semibold leading-9">Set up your style</h1>
      <ol className="mt-4 flex flex-wrap gap-2">
        {ONBOARD_STEPS.map((label, index) => (
          <li key={label} className={`rounded-full px-2.5 py-1 text-[12px] ${index === step ? "bg-[var(--accent)] text-white" : "bg-[var(--raised)] text-[var(--muted)]"}`}>
            {index + 1} {label}
          </li>
        ))}
      </ol>
      {step === 0 && (
        <div className="mt-6">
          <p className="text-[13px] text-[var(--muted)]">{copy["EM-CAT-01"]}</p>
          <Input className="mt-3" data-testid="catalog-path" value={catalog} onChange={(event) => setCatalog(event.target.value)} placeholder="/path/to/catalog.lrcat" />
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="primary" disabled={!catalog} onClick={() => void scan()}>
              Choose catalog…
            </Button>
            <Button
              onClick={() => {
                if (extra.trim()) setCatalog(extra.trim())
              }}
            >
              Add another catalog
            </Button>
          </div>
          <Input className="mt-3" value={extra} onChange={(event) => setExtra(event.target.value)} placeholder="Another .lrcat path" />
          {error && (
            <p className="mt-3 text-[var(--bad)]" role="alert" data-testid="onboard-error">
              {error}
            </p>
          )}
        </div>
      )}
      {step === 1 && report && (
        <div className="mt-6 space-y-3 text-[13px]" data-testid="inventory">
          <p>Found {report.edit_types.hand} edited photos across 1 catalog.</p>
          <p>
            {report.originals.online} originals online · {report.originals.offline_smart_preview} with Smart Previews · {report.originals.missing} missing.
          </p>
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Stat label="Bodies" value={String(report.by_body.length)} />
            <Stat label="Lenses" value={String(report.by_lens.length)} />
            <Stat label="Years" value={String(report.by_year.length)} />
            <Stat label="Process versions" value={String(report.by_process_version.length)} />
            <Stat label="Hand-edited" value={String(report.edit_types.hand)} />
            <Stat label="Third-party AI" value={String(report.edit_types.third_party_ai)} />
            <Stat label="Untouched" value={String(report.edit_types.untouched)} />
            <Stat label="Shoots" value={String(report.shoots)} />
            <Stat label="Originals online" value={String(report.originals.online)} />
            <Stat label="Offline, Smart Preview available" value={String(report.originals.offline_smart_preview)} />
            <Stat label="Missing" value={String(report.originals.missing)} />
            <Stat label="Pairing rate" value={`${Math.round(report.pairing.rate * 100)}%`} />
          </dl>
          {(report.originals.missing > 0 || report.originals.offline_smart_preview > 0) && (
            <div className="rounded-xl border border-[var(--line)] bg-[var(--panel)] p-4" data-testid="w-off-01">
              <p className="font-semibold">{copy["W-OFF-01"]}</p>
              <ul className="mt-3 divide-y divide-[var(--line)] text-[13px]">
                {(report.volumes || []).map((volume) => (
                  <li key={volume.name} className="flex justify-between py-2">
                    <span className="text-[var(--muted)]">{volume.name}</span>
                    <span>{volume.status}</span>
                  </li>
                ))}
              </ul>
              <Button className="mt-3" onClick={() => setStep(0)}>
                Locate originals…
              </Button>
            </div>
          )}
          {report.pairing_below_target && (
            <div className="rounded border border-[var(--warn)]/40 bg-[var(--warn)]/10 p-3" data-testid="pairing-warning">
              <p className="text-[var(--ink)]">{copy["W-PAIR-01"]}</p>
              <p className="mt-1 text-[var(--muted)]">
                Paired: {report.pairing.paired} of {report.pairing.edits} edits. We learn your look from the slider data on every edit, so your style still trains fully. Unpaired frames just can’t be culled or previewed until their originals are connected.
              </p>
            </div>
          )}
          <div className="flex gap-2">
            <Button onClick={() => setStep(0)}>Back</Button>
            <Button variant="primary" onClick={() => setStep(2)}>
              Next
            </Button>
          </div>
        </div>
      )}
      {step === 2 && report && (
        <div className="mt-6 space-y-3 text-[13px]" data-testid="style-discovery">
          <h2 className="text-[15px] font-medium text-[var(--ink)]">Style discovery</h2>
          {report.edit_types.hand === 0 ? (
            <p>{copy["EM-STY-01"]}</p>
          ) : (
            <>
              <p>Base preset detected</p>
              <p className="text-[var(--muted)]">Style clusters follow the {report.by_body.length} bodies and {report.by_year.length} years in this catalog.</p>
              <p className="text-[var(--muted)]">Drift by year is not in the inventory read. No per-year exposure numbers are shown.</p>
            </>
          )}
          <div className="flex gap-2">
            <Button onClick={() => setStep(1)}>Back</Button>
            <Button variant="primary" onClick={() => setStep(3)}>
              Next
            </Button>
          </div>
        </div>
      )}
      {step === 3 && (
        <div className="mt-6 space-y-3 text-[13px]" data-testid="choose-look">
          <h2 className="text-[15px] font-medium text-[var(--ink)]">Choose look</h2>
          <label className="block text-[var(--muted)]">
            Style name
            <Input className="mt-1" value={styleName} placeholder="e.g. SP" onChange={(event) => setStyleName(event.target.value)} />
          </label>
          <div className="flex gap-2">
            <Button onClick={() => setStep(2)}>Back</Button>
            <Button variant="primary" onClick={() => setStep(4)}>
              Next
            </Button>
          </div>
        </div>
      )}
      {step === 4 && (
        <div className="mt-6 space-y-3 text-[13px]" data-testid="prepare-previews">
          <h2 className="text-[15px] font-medium text-[var(--ink)]">Prepare previews</h2>
          <p>Results will be written to a test folder. Your originals aren't touched.</p>
          <p className="text-[var(--muted)]">Preview files are built when a shoot is imported. This catalog step does not decode raws.</p>
          <div className="flex gap-2">
            <Button onClick={() => setStep(3)}>Back</Button>
            <Button variant="primary" onClick={() => setStep(5)}>
              Next
            </Button>
          </div>
        </div>
      )}
      {step === 5 && (
        <div className="mt-6 space-y-3 text-[13px]" data-testid="train-step">
          <h2 className="text-[15px] font-medium text-[var(--ink)]">Train</h2>
          <p className="text-[var(--muted)]">Start training grades this catalog and leaves the active preset version unchanged.</p>
          {error && (
            <div role="alert">
              <p>{copy["E-TRN-01"]}</p>
              <p className="text-[var(--muted)]">{error}</p>
            </div>
          )}
          <div className="flex gap-2">
            <Button onClick={() => setStep(4)}>Back</Button>
            <Button variant="primary" data-testid="start-training" onClick={() => void gradeCatalog()}>
              Start training
            </Button>
          </div>
        </div>
      )}
      {step === 6 && (
        <div className="mt-6 space-y-3 text-[13px]" data-testid="save-step">
          <h2 className="text-[15px] font-medium text-[var(--ink)]">Save and test</h2>
          <p>Data grade: {grade || "—"}</p>
          <p className="text-[var(--muted)]">{trainNote}</p>
          <p className="text-[var(--muted)]">Style name {styleName || "SP"} is not written as a new version. The active preset stays SP 1.0.0.</p>
          <Button data-testid="run-dry-run" onClick={() => setTrainNote("Results will be written to a test folder. Your originals aren't touched.")}>
            Run dry run
          </Button>
        </div>
      )}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[var(--line)] px-3 py-2">
      <div className="text-[11px] text-[var(--faint)]">{label}</div>
      <div className="num text-[13px]">{value}</div>
    </div>
  )
}

type WritePlan = {
  to_write: number
  skipped_user_edited: number
  skipped_raw_jpeg: number
  pv_warnings: number
  backup_location: string
  process_version: string
  catalog_newer_warning?: boolean
}

type WriteResult = {
  files_updated: number
  files: string[]
  failures: { frame_id: string; error: string }[]
  clamped?: { frame_id: string }[]
}

export function WritePage() {
  const { shootId = "" } = useParams()
  return <WriteShoot key={shootId} shootId={shootId}/>
}

function WriteShoot({shootId}: {shootId:string}) {
  const [plan, setPlan] = useState<WritePlan | null>(null)
  const [beside, setBeside] = useState(false)
  const [savedMeta, setSavedMeta] = useState(false)
  const [result, setResult] = useState<WriteResult | null>(null)
  const [showBackups, setShowBackups] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void api<WritePlan>(`/shoots/${shootId}/write-plan`, { method: "POST" })
      .then(setPlan)
      .catch((err: Error) => setError(err.message || copy["E-WRT-01"]))
  }, [shootId])

  if (error && !plan) {
    return (
      <p className="m-6 text-[var(--bad)]" role="alert" data-testid="write-error">
        {error}
      </p>
    )
  }
  if (!plan) return <div className="m-6 h-32 animate-pulse rounded bg-[var(--raised)]" data-testid="write-loading" />
  const blocked = Boolean(plan.catalog_newer_warning) && !savedMeta
  const failed = result?.failures.length || 0
  return (
    <div className="mx-auto max-w-xl px-4 py-6" data-testid="write-page">
      <h1 className="text-[28px] font-semibold leading-9">Write to Lightroom</h1>
      <dl className="mt-4 space-y-2 text-[13px]">
        <Row label="To write" value={plan.to_write} />
        <Row label="Skipped: edited by you" value={plan.skipped_user_edited} />
        <Row label="Skipped: JPEG of RAW+JPEG" value={plan.skipped_raw_jpeg} />
        <Row label="Process Version warnings" value={plan.pv_warnings} />
      </dl>
      <p className="mt-3 text-[12px] text-[var(--muted)]">Backup location {plan.backup_location}</p>
      <p className="mt-2 text-[12px] text-[var(--muted)]">{copy["W-WRT-02"]}</p>
      {plan.catalog_newer_warning && (
        <div className="mt-4 rounded-lg border border-[var(--warn)]/40 p-3 text-[13px]" data-testid="catalog-newer">
          <p>{copy["W-WRT-01"]}</p>
          <label className="mt-2 flex items-center gap-2">
            <input type="checkbox" checked={savedMeta} onChange={(event) => setSavedMeta(event.target.checked)} />
            I've saved metadata in Lightroom
          </label>
        </div>
      )}
      <label className="mt-4 flex items-center gap-2 text-[13px]">
        <input type="checkbox" checked={beside} onChange={(event) => setBeside(event.target.checked)} />
        Write next to the raw files
      </label>
      <p className="mt-1 text-[12px] text-[var(--faint)]">Off by default. Sidecars go to the app staging folder until you opt in. Raws are never modified.</p>
      {plan.to_write === 0 && <p className="mt-3" data-testid="write-empty">{copy["EM-WRT-01"]}</p>}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          variant="primary"
          data-testid="write-xmp"
          disabled={plan.to_write === 0 || blocked}
          onClick={() => {
            setError(null)
            void api<WriteResult>(`/shoots/${shootId}/write-xmp`, {
              method: "POST",
              body: JSON.stringify({ beside }),
            })
              .then(setResult)
              .catch((err: Error) => setError(err.message || copy["E-WRT-01"]))
          }}
        >
          Write {plan.to_write} files
        </Button>
        <Button data-testid="reveal-backups" onClick={() => setShowBackups(true)}>
          Reveal backups
        </Button>
        <Button
          data-testid="retry-failed"
          disabled={!result || failed === 0}
          onClick={() => {
            setError(null)
            void api<WriteResult>(`/shoots/${shootId}/write-xmp`, {
              method: "POST",
              body: JSON.stringify({ beside }),
            })
              .then(setResult)
              .catch((err: Error) => setError(err.message || copy["E-WRT-01"]))
          }}
        >
          Retry failed
        </Button>
      </div>
      {showBackups && <p className="mt-3 text-[12px] text-[var(--muted)]" data-testid="backup-path">{plan.backup_location}</p>}
      {error && plan && (
        <p className="mt-3 text-[13px] text-[var(--bad)]" role="alert" data-testid="write-error">
          {error}
        </p>
      )}
      {result && (
        <div className="mt-4 text-[13px]" data-testid="write-result">
          <p>{result.files_updated} files updated.{failed ? ` ${failed} couldn't be written.` : ""}</p>
          {failed > 0 && <p className="mt-1 text-[var(--bad)]">{copy["E-WRT-01b"].replace("{N}", String(failed))}</p>}
          {(result.clamped?.length ?? 0) > 0 && (
            <p className="mt-1 text-[var(--warn)]">
              {copy["E-WRT-03"]} {copy["E-WRT-03b"]}
            </p>
          )}
          {result.files_updated === 0 && failed === 0 && <p className="mt-1">{copy["EM-WRT-01"]}</p>}
          <p className="mt-2 text-[var(--muted)]">{copy.readMetadata}</p>
        </div>
      )}
    </div>
  )
}

function Row({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex justify-between border-b border-[var(--line)] py-2">
      <dt>{label}</dt>
      <dd className="num">{value}</dd>
    </div>
  )
}

export function KickstartPage() {
  const { shootId = "" } = useParams()
  const [report, setReport] = useState<{ frames: { frame_id: string; filename: string; status: string }[]; note: string | null; edited: number; count: number } | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  function load() {
    void api<NonNullable<typeof report>>(`/shoots/${shootId}/kickstart`).then(setReport)
  }
  useEffect(load, [shootId])

  return (
    <div className="mx-auto max-w-4xl px-4 py-6" data-testid="kickstart">
      <h1 className="text-[28px] font-semibold leading-9">Kickstart</h1>
      <p className="mt-1 max-w-xl text-[13px] text-[var(--muted)]">Edit these 20 photos in Lightroom, then save metadata. We'll match the rest.</p>
      {report?.note === "EM-KS-01" && <p className="mt-3 text-[13px]" data-testid="kickstart-short">{copy["EM-KS-01"]}</p>}
      <p className="mt-2 text-[13px] text-[var(--muted)]">{report ? `${report.edited} of ${report.count} edited` : "0 of 20 edited"}</p>
      <p className="text-[12px] text-[var(--faint)]">Not started · Edited · Applied to shoot</p>
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {report?.frames.map((frame) => (
          <div key={frame.frame_id} className="overflow-hidden rounded border border-[var(--line)]">
            <PhotoThumb src={previewUrl(frame.frame_id)} />
            <div className="px-2 py-1.5 text-[12px]">
              <div className="truncate">{frame.filename}</div>
              <div className="text-[var(--muted)]">{frame.status === "edited" ? "Edited" : frame.status === "applied_to_shoot" ? "Applied to shoot" : "Not started"}</div>
            </div>
          </div>
        ))}
      </div>
      <Button
        className="mt-4"
        variant="primary"
        disabled={!report || report.edited < 1}
        onClick={() => {
          void api(`/shoots/${shootId}/kickstart/apply`, { method: "POST" })
            .then(() => setMessage("Applied to the rest of the shoot."))
            .catch((err: Error) => setMessage(err.message))
        }}
      >
        Apply to shoot
      </Button>
      {message && <p className="mt-2 text-[13px]">{message}</p>}
    </div>
  )
}

export function BeforePage() {
  const { shootId = "" } = useParams()
  const [locks, setLocks] = useState("Exposure2012")
  const [saved, setSaved] = useState(false)
  const [frames, setFrames] = useState<Frame[]>([])
  useEffect(() => {
    void api<{ frames: Frame[] }>(`/shoots/${shootId}/frames`).then((payload) => setFrames(payload.frames))
  }, [shootId])
  return (
    <div className="mx-auto max-w-xl px-4 py-6" data-testid="before-ai">
      <h1 className="text-[28px] font-semibold leading-9">Before AI</h1>
      <h2 className="mt-4 text-[13px] font-medium">Base adjustments</h2>
      <p className="mt-2 text-[13px] text-[var(--muted)]">{copy["EM-PRE-01"]}</p>
      <h2 className="mt-5 text-[13px] font-medium">Slider locks</h2>
      <p className="text-[12px] text-[var(--muted)]">Don't change · Limit to · Min · Max</p>
      <p className="text-[12px] text-[var(--faint)]">Locked frames and sliders are never changed by AI.</p>
      <Input className="mt-2" value={locks} onChange={(event) => setLocks(event.target.value)} />
      <Button
        className="mt-3"
        onClick={() => {
          const names = locks.split(",").map((item) => item.trim()).filter(Boolean)
          const body: Record<string, { mode: string }> = {}
          for (const name of names) body[name] = { mode: "lock" }
          void api(`/shoots/${shootId}/constraints`, { method: "PUT", body: JSON.stringify({ locks: body, seed_ids: frames.slice(0, 1).map((frame) => frame.id) }) }).then(() => setSaved(true))
        }}
      >
        Add lock
      </Button>
      {saved && <p className="mt-2 text-[13px] text-[var(--good)]">Locks saved for the next edit.</p>}
      <h2 className="mt-6 text-[13px] font-medium">Seed frames</h2>
      <p className="text-[12px] text-[var(--muted)]">{frames.length ? `0 of ${Math.min(20, frames.length)} seed frames edited` : "No frames yet."}</p>
      <h2 className="mt-6 text-[13px] font-medium">Manual picks</h2>
      <p className="text-[12px] text-[var(--muted)]">Your pick. AI won't change it.</p>
      <ol className="mt-4 space-y-1 text-[12px] text-[var(--muted)]">
        <li>1 Manual lock</li>
        <li>2 Per-shoot constraint</li>
        <li>3 Shoot adapter</li>
        <li>4 Style prediction</li>
        <li>5 Base</li>
      </ol>
    </div>
  )
}
