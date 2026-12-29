import { welcome, presetFor } from "../lib/welcome.ts"
import { usePickerFocus } from "../lib/usePickerFocus.ts"
import { pastedFolder, singleFolder, useFolderDrop } from "../lib/useFolderDrop.ts"
import { choosePhotoFolder } from "../lib/folders.ts"
import { Backup } from "../components/Backup.tsx"
import { useEffect, useRef, useState } from "react"
import { FolderOpen, CircleCheck, LoaderCircle, RotateCw, LockKeyhole, Images, Flag, Sparkles } from "lucide-react"
import { useLocation, useNavigate, useSearchParams } from "react-router-dom"

import { Button } from "../components/ui/button.tsx"
import { copy } from "../copy.ts"
import { api, ApiError, waitJob, type Job, type PresetInfo } from "../lib/api.ts"
import { formatBytes, formatInt } from "../lib/format.ts"
import { useStatusBar } from "../status.ts"

type Inspect = {
  count: number
  suffix: string
  cameras: string[]
  formats?: Record<string, number>
  excluded?: number
  excluded_jpegs?: number
  pair_examples?: string[]
  unavailable?: number
  previews?: { name: string; jpeg: string }[]
}

function ContactSheet({ report }: {report: Inspect | null}) {
  if (!report?.previews?.length) return null
  return <div className="import-contact" data-testid="import-contact">
    {report.previews.map((preview, index) =>
      <img key={index} src={"data:image/jpeg;base64," + preview.jpeg} alt={preview.name} title={preview.name} />)}
  </div>
}

// Keep the full path in the editable field. Show the source drive and leaf
// folders at rest, so long paths never push the shoot name out of view.
function SourceFolder({path, sample}: {path: string; sample: boolean}) {
  const parts = path.split("/").filter(Boolean)
  const drive = parts[0] === "Volumes" ? parts[1] : null
  const name = sample ? "Sample shoot" : parts.at(-1) || path
  return <span className="source-folder" aria-hidden="true">
    <FolderOpen size={16}/>
    <strong>{name}</strong>
    {!sample && drive && drive !== name && <span>{drive}</span>}
  </span>
}

const workflows = [
  ["import", Images, "Import", "Organize only"],
  ["cull", Flag, "Cull", "Suggest picks"],
  ["edit", Sparkles, "Cull & edit", "Review AI edits"],
] as const

function ProgressSteps({workflow, step}: {workflow: string; step?: string}) {
  const active = ["predict", "edit", "render"].includes(step || "") ? 2 :
    ["signals", "grouping", "rank", "pick"].includes(step || "") ? 1 : 0
  return <ol className="import-steps" aria-label="Workflow progress">
    {["Import", "Cull", "Edit"].slice(0, workflow === "edit" ? 3 : workflow === "cull" ? 2 : 1).map((title, i) =>
      <li key={title} aria-current={active === i ? "step" : undefined}>
        {active > i ? <CircleCheck size={15} /> : active === i ? <LoaderCircle size={15} className="motion-safe:animate-spin" /> : <span/>}
        {title}
      </li>)}
  </ol>
}

async function followImport(id: string, signal: AbortSignal, update: (job: Job) => void, reconnect: (value: boolean) => void) {
  let failures = 0
  while (!signal.aborted) {
    try {
      return await waitJob(id, job => {
        failures = 0
        reconnect(false)
        update(job)
      }, signal)
    } catch (error) {
      if (signal.aborted || (error instanceof ApiError && (error.code === "E-JOB" || error.status < 500))) throw error
      reconnect(true)
      await new Promise(resolve => setTimeout(resolve, Math.min(4000, 500 * 2 ** failures++)))
    }
  }
  throw signal.reason
}

export function ImportPage() {
  const navigate = useNavigate()
  const { setText } = useStatusBar()
  const location = useLocation()
  const [path, setPath] = useState<string>(() => typeof location.state?.backupPath === "string" ? location.state.backupPath : "")
  const [name, setName] = useState("")
  const pickedPreset = useRef(false)
  const [preset, setPreset] = useState("ey")
  const [looks, setLooks] = useState<PresetInfo[]>([])
  const [params] = useSearchParams()
  const [choose, setChoose] = useState(false)
  const rememberBrowse = usePickerFocus(choose)
  const [workflow, setWorkflow] = useState("cull")
  const destination = workflow === "edit" ? "edit?review=1" : "cull"
  const pending = useRef<AbortController | null>(null)
  const sampleRequest = useRef<AbortController | null>(null)
  const [retry, setRetry] = useState(0)
  const [samplePath, setSamplePath] = useState("")
  const [loadingSample, setLoadingSample] = useState(false)
  const [reconnecting, setReconnecting] = useState(false)
  const [started, setStarted] = useState(false)
  const [importCount, setImportCount] = useState(0)
  useEffect(() => () => {
    pending.current?.abort()
    sampleRequest.current?.abort()
  }, [])
  const [imported, setImported] = useState("")
  useEffect(() => {
    if (params.get("sample") === "1") void loadSample()
  }, [params])
  const [includePairs, setIncludePairs] = useState(false)
  const [skipReasons, setSkipReasons] = useState<Record<string,string>>({})
  const [skipPage, setSkipPage] = useState(0)
  const [skipFilter, setSkipFilter] = useState("")
  const [inspection, setInspection] = useState<{ path: string; row: Inspect | null } | null>(null)
  const folderPath = path.trim()
  const [available,setAvailable]=useState<number>()
  useEffect(()=>{
    const controller=new AbortController()
    api<{free_bytes?:number}>("/settings",{signal:controller.signal,cache:"no-store"})
      .then(info=>{if(!controller.signal.aborted)setAvailable(info.free_bytes)})
      .catch(()=>{/* Import can continue if the disk report is unavailable. */})
    return ()=>controller.abort()
  },[])
  const inspected = !!folderPath && inspection?.path === folderPath
  const report = inspected ? inspection.row : null
  const pairs = report?.excluded_jpegs ?? 0
  const inspect = report && includePairs && pairs ? {
    ...report, count:report.count+pairs,
    formats:{...report.formats,JPEG:(report.formats?.JPEG ?? 0)+pairs},
    excluded:(report.excluded ?? pairs)-pairs, excluded_jpegs:0,
  } : report
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [skipped, setSkipped] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [dropPath, setDropPath] = useState(() => typeof location.state?.finderPath === "string"
    ? singleFolder([location.state.finderPath]) ?? "" : "")
  const [dropError, setDropError] = useState("")
  const drop = useFolderDrop(!choose && !busy && !imported, paths => {
    if (pending.current) return
    const candidate = singleFolder(paths)
    cancelSample()
    if (!candidate) {
      setDropError("Choose one photo folder at a time.")
      return
    }
    setDropPath(candidate)
  })

  const canImport = !!inspect?.count && !dropError && !dropPath && !loadingSample && !choose && !busy
  useEffect(() => {
    setText(busy ? `${copy["L-ING-01"]} ${job?.message || ""}`.trim() : canImport ? "Ready to import" : "")
    return () => setText("")
  }, [busy, canImport, job, setText])

  useEffect(() => {
    const request = new AbortController()
    void Promise.all([api<{ presets: PresetInfo[] }>("/presets",{signal:request.signal}), welcome(request.signal).catch(()=>null)])
      .then(([payload, preferences]) => {
        if(request.signal.aborted) return
        const active = payload.presets.filter((item) => item.status === "active")
        const unique = new Map<string, PresetInfo>()
        for (const item of active) unique.set(item.id, item)
        setLooks([...unique.values()])
        const suggested = presetFor(preferences?.genre)
        if(!pickedPreset.current && unique.has(suggested)) setPreset(suggested)
      })
      .catch(() => undefined)
    return ()=>request.abort()
  }, [])

  useEffect(() => {
    const target = dropPath || folderPath
    if (!target || loadingSample || (!dropPath && inspected)) return
    const controller = new AbortController()
    const timer = window.setTimeout(
      () =>
        api<Inspect>(`/import/inspect?path=${encodeURIComponent(target)}&previews=true`, {signal: controller.signal})
          .then((row) => {
            if (controller.signal.aborted) return
            if (dropPath) {
              setDropPath("")
              if (document.querySelector('[role="dialog"],[role="alertdialog"]')) return
              if (!row.count) {
                setDropError("No usable RAW files or JPEGs in this folder.")
                return
              }
              if (dropPath.replace(/\/+$/, "") !== folderPath.replace(/\/+$/, "")) {
                setIncludePairs(false)
                setName("")
              }
              setError("")
              setPath(dropPath)
            }
            setInspection({path: target, row})
          })
          .catch(() => {
            if (controller.signal.aborted) return
            if (dropPath) {
              setDropPath("")
              setDropError("Drop a readable folder here or choose one in Finder.")
            } else setInspection({path: folderPath, row: null})
          }),
      300,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [folderPath, retry, loadingSample, dropPath, inspected])

  function cancelSample() {
    setDropPath("")
    setDropError("")
    sampleRequest.current?.abort()
    setLoadingSample(false)
  }

  async function loadSample() {
    cancelSample()
    const request = new AbortController()
    sampleRequest.current = request
    setLoadingSample(true)
    setError("")
    const sample = await api<{ path: string; name: string; exists?: boolean }>("/fixtures/sample-shoot", {signal: request.signal}).catch(() => null)
    if (request.signal.aborted) return
    setLoadingSample(false)
    if (!sample || sample.exists === false) return setError("Sample photos unavailable. Choose your own folder.")
    setInspection(null)
    setIncludePairs(false)
    setSamplePath(sample.path)
    setPath(sample.path)
    setName("")
    setRetry(n => n + 1)
  }

  async function browse() {
    const warning = dropError
    cancelSample()
    setChoose(true)
    setError("")
    try {
      const folder = await choosePhotoFolder("source")
      if (folder.path) {
        setInspection(null)
        setRetry(n => n + 1)
        setIncludePairs(false)
        setPath(folder.path)
        setName("")
      } else setDropError(warning)
    } catch (err) {
      setDropError(warning)
      setError(err instanceof Error ? err.message : "Paste a folder path to continue.")
    } finally {
      setChoose(false)
    }
  }

  async function start() {
    if (!canImport || pending.current) return
    setStarted(false)
    setReconnecting(false)
    setError(null)
    setSkipped([])
    setBusy(true)
    setJob(null)
    const request = new AbortController()
    pending.current = request
    try {
      const created = await api<{ job_id: string }>("/shoots", {
        method: "POST",
        body: JSON.stringify({ path: path.trim(), name: name.trim() || undefined, preset, workflow, include_pairs:includePairs && pairs>0 }),
      })
      if (request.signal.aborted) return
      setStarted(true)
      const done = await followImport(created.job_id, request.signal, setJob, setReconnecting)
      if (request.signal.aborted) return
      const result = done.result as { shoot_id: string; skipped?: string[]; skip_reasons?:Record<string,string>; imported: number }
      setImportCount(result.imported)
      setImported(result.shoot_id)
      if (result.skipped?.length) {
        setSkipReasons(result.skip_reasons ?? {})
        setSkipped(result.skipped)
        return
      }
      navigate(`/shoots/${result.shoot_id}/${destination}`)
    } catch (err) {
      if (request.signal.aborted) return
      setError(err instanceof Error ? err.message : "Import didn't complete. Files already imported are kept.")
    } finally {
      pending.current = null
      if (!request.signal.aborted) setBusy(false)
    }
  }

  const term = skipFilter.trim().toLowerCase()
  const matches = term ? skipped.filter(file=>file.toLowerCase().includes(term) || skipReasons[file]?.toLowerCase().includes(term)) : skipped
  const progress = job ? Math.round((job.progress || 0) * 100) : 0
  const folderName = folderPath.split("/").filter(Boolean).pop()
  const title = name.trim() || folderName || "Shoot"
  const formats = inspect?.formats ? Object.entries(inspect.formats).map(([ext,n]) =>
    n === inspect.count ? ext : `${formatInt(n)} ${ext}`).join(" · ") : inspect?.suffix
  const ignored = inspect?.excluded_jpegs || 0
  const others = (inspect?.excluded || 0) - ignored - (inspect?.unavailable ?? 0)

  if (busy || imported) return (
    <div className="studio-import import-running">
      <div className="import-heading">
        <h1>{busy ? title : "Import complete"}</h1>
        <p>{busy ? `${formatInt(inspect?.count || 0)} ${inspect?.count === 1 ? "photo" : "photos"} · ${formats}` : title}</p>
      </div>
      <ContactSheet report={inspect}/>
      {busy ? <>
        <ProgressSteps workflow={workflow} step={job?.step} />
        <div role="status" className="import-progress">
          <div><span>{reconnecting ? "Reconnecting to your import…" : job?.message || "Preparing photos…"}</span><span>{progress}%</span></div>
          <progress className="import-meter" value={progress} max={100} aria-label="Shoot progress" />
        </div>
        <div className="import-actions">
          <Button disabled={!started} data-testid="background-import" onClick={() => navigate("/shoots")}>Continue in background</Button>
        </div>
      </> : <>
        <p className="import-receipt" role="status"><CircleCheck size={17}/>{formatInt(importCount)} {importCount === 1 ? "photo" : "photos"} imported</p>
        <details className="import-skipped">
          <summary>{formatInt(skipped.length)} {skipped.length === 1 ? "file" : "files"} skipped</summary>
          <p>Originals stay in place. Sidecars can provide settings without adding photos.</p>
          <input type="search" aria-label="Find skipped files" placeholder="Filter by name or reason" value={skipFilter} onChange={e=>{setSkipFilter(e.target.value);setSkipPage(0)}}/>
          <ul key={skipPage}>{matches.slice(skipPage*100,skipPage*100+100).map(file => <li key={file}>{file} <span>{skipReasons[file]}</span></li>)}</ul>
          {matches.length>100 && <div className="flex items-center justify-between mt-2">
            <Button size="sm" disabled={!skipPage} onClick={()=>setSkipPage(skipPage-1)}>Previous</Button>
            <span aria-live="polite">{formatInt(skipPage*100+1)}–{formatInt(Math.min(matches.length,skipPage*100+100))} of {formatInt(matches.length)}</span>
            <Button size="sm" disabled={(skipPage+1)*100>=matches.length} onClick={()=>setSkipPage(skipPage+1)}>Next</Button>
          </div>}
          {!matches.length && <p>No matching files.</p>}
        </details>
        <div className="import-actions">
          <Button variant="primary" onClick={() => navigate(`/shoots/${imported}/${destination}`)}>Open shoot</Button>
        </div>
      </>}
    </div>
  )

  return (
    <div className="studio-import">
      <div className="import-heading">
        <div className="backup-heading">
          <h1>Import photos</h1>
          <Backup folder={folderPath} onUsePrimary={value => {
            cancelSample()
            setIncludePairs(false)
            setInspection(null)
            setPath(value)
            setRetry(n => n + 1)
          }}/>
        </div>
        <p>Choose a folder of RAWs or JPEGs. Your originals stay in place.</p>
      </div>
      <fieldset disabled={choose} className="space-y-5">
        <div className="import-source">
          <div className="mb-2 flex items-center justify-between">
            <label htmlFor="path">Photo folder</label>
            <button className="text-[var(--accent-tint)]" data-testid="use-sample" onClick={() => void loadSample()}>
              {loadingSample ? "Loading sample…" : "Try sample shoot"}
            </button>
          </div>
          <div className="folder-source" data-empty={!folderPath} data-drag={drop.hover}>
            <button type="button" className="folder-choose" aria-label="Browse"
              onClick={event => {rememberBrowse(event.currentTarget); void browse()}}>
              <FolderOpen size={folderPath?16:31} strokeWidth={1.55}/>
              <strong>{choose ? "Choosing…" : folderPath ? "Browse" : drop.hover ? "Release to preview" :
                drop.ready ? "Drop a folder or click to browse" : "Choose a photo folder"}</strong>
            </button>
            <div className="source-location" title={folderPath || undefined}>
            <input
              id="path" data-folder-target=""
              data-testid="import-path"
              placeholder={drop.ready ? "Or paste a folder from Finder with ⌘V" : "Or paste a folder path"}
              className="studio-input w-full" data-drop={drop.hover || undefined}
              value={path}
              onPaste={event => {
                const text = event.clipboardData.getData("text/plain")
                if (!/^file:/i.test(text) && !/[\r\n]/.test(text)) return
                event.preventDefault()
                cancelSample()
                const candidate = pastedFolder(text)
                if (candidate) setDropPath(candidate)
                else setDropError("Paste one local folder path at a time.")
              }}
              onChange={(e) => {
                cancelSample()
                if (e.target.value.trim() !== folderPath) setInspection(null)
                setIncludePairs(false)
                setPath(e.target.value)
                setError("")
              }}
            />
            {!!inspect?.count && <SourceFolder path={folderPath} sample={samplePath === folderPath}/>}
            </div>
          </div>
          {dropError && <div role="alert" className="folder-problem folder-recovery mt-2">
            <span>{dropError}</span>
            {!!inspect?.count && <button type="button" onClick={() => setDropError("")}>Keep current folder</button>}
          </div>}
          <div role="status" className="folder-feedback" data-testid="folder-feedback">
            {drop.hover ? <span>Release to preview this folder</span> :
              dropPath ? <span className="folder-check"><LoaderCircle size={14} className="motion-safe:animate-spin"/>Checking folder…</span> :
              folderPath && !loadingSample && (inspect?.count ?
              <div className="folder-report">
                <ContactSheet report={inspect}/>
                <div>
                  <strong><CircleCheck size={15}/> {formatInt(inspect.count)} {inspect.count === 1 ? "photo" : "photos"} found</strong>
                  <p>{[formats, ...inspect.cameras].filter(Boolean).join(" · ")}</p>
                  {available!=null && <p className="folder-available">{formatBytes(available)} available for previews on this Mac</p>}
                  {pairs>0 && <div className="import-pairs">
                    <label><input type="checkbox" checked={includePairs} onChange={e=>setIncludePairs(e.target.checked)}/>
                      Include {formatInt(pairs)} paired {pairs===1?"JPEG":"JPEGs"}
                    </label>
                    <p>Matches a RAW filename in the same folder. {report?.pair_examples?.slice(0,2).join(" · ")}{pairs>2 && report?.pair_examples?.length ? "…" : ""}</p>
                  </div>}
                  {!!inspect.unavailable && <p className="folder-exclusions">{formatInt(inspect.unavailable)} {inspect.unavailable===1?"item":"items"} empty or unavailable.</p>}
                  {(ignored > 0 || others > 0) && <p className="folder-exclusions">
                    {ignored > 0 && `${formatInt(ignored)} ${ignored === 1 ? "JPEG" : "JPEGs"} excluded`}
                    {ignored > 0 && others > 0 && " · "}
                    {others > 0 && `${formatInt(others)} other ${others === 1 ? "file" : "files"} excluded`}
                  </p>}
                </div>
              </div>
              : inspected ? <div className="folder-problem">
                <span>{inspect?.unavailable ? "No usable photos found. Check empty files and folder access." : inspect ? "No RAW files or JPEGs found in this folder." : "Can’t read this folder. Check the path or use Browse."}</span>
                <button data-testid="retry-folder" onClick={() => {setInspection(null);setRetry(n => n + 1)}}><RotateCw size={13}/>Retry</button>
              </div> : <span className="folder-check"><LoaderCircle size={14} className="motion-safe:animate-spin"/>Checking folder…</span>)}
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <label>
            Shoot name
            <input
              className="studio-input mt-2 w-full"
              placeholder={folderName || "Folder name"}
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) void start() }}
            />
          </label>
          <label>
            Preset
            <select className="studio-input mt-2 w-full" value={preset} onChange={(e) => {pickedPreset.current=true;setPreset(e.target.value)}}>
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
          <p className="mb-2">After import</p>
          <div className="import-options">
            {workflows.map(([id, Icon, title, caption]) => (
              <label key={id}>
                <input
                  className="sr-only"
                  type="radio"
                  name="workflow"
                  data-testid={"workflow-" + id}
                  checked={workflow === id}
                  onChange={() => setWorkflow(id)}
                />
                <Icon size={21} strokeWidth={1.65} />
                {workflow===id && <CircleCheck className="workflow-check" aria-hidden="true" size={17}/>}
                <strong>{title}</strong>
                <span>{caption}</span>
              </label>
            ))}
          </div>
        </div>
      </fieldset>
      {error && <p className="mt-4 text-[13px] text-[var(--bad)]" role="alert">{error}</p>}
      <div className="import-actions">
        <span><LockKeyhole size={14} />Originals stay local</span>
        <Button variant="ghost" onClick={() => navigate("/shoots")}>Cancel</Button>
        <Button data-testid="start-import" variant="primary" disabled={!canImport} onClick={() => void start()}>
          {workflow === "edit" ? "Import, cull & edit" : workflow === "cull" ? "Import & cull" : "Import"}
        </Button>
      </div>
    </div>
  )
}
