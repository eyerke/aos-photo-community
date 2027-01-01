import { SkippedFiles } from "../components/ImportReceipt.tsx"
import { cleanFolder, importMessage, importTarget, forgetImport, leaveImport, shootTitle, type ImportResult, type ImportTask } from "../lib/importFlow.ts"
import { destination as openShoot } from "../lib/shootFlow.ts"
import { welcome, presetFor } from "../lib/welcome.ts"
import { usePickerFocus } from "../lib/usePickerFocus.ts"
import { pastedFolder, singleFolder, useFolderDrop } from "../lib/useFolderDrop.ts"
import { choosePhotoFolder } from "../lib/folders.ts"
import { Backup } from "../components/Backup.tsx"
import { useEffect, useRef, useState, type KeyboardEvent } from "react"
import { Pencil, ArrowRight, FolderOpen, CircleCheck, LoaderCircle, RotateCw, LockKeyhole, Images, Flag, Sparkles, FolderCheck, Columns2, Expand, ChevronLeft, ChevronRight } from "lucide-react"
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom"

import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { copy } from "../copy.ts"
import { api, ApiError, waitJob, type Job, type Shoot, type PresetInfo } from "../lib/api.ts"
import { printLayout } from "../lib/printLayout.ts"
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

function ContactSheet({ report, inspect=false }: {report: Inspect | null; inspect?:boolean}) {
  const [ratios,setRatios] = useState<number[]>([])
  const [index,setIndex] = useState<number>()
  if (!report?.previews?.length) return null
  const pictures = report.previews.slice(0,3)
  const layout = printLayout(pictures.map((_,i)=>ratios[i]), 1.78)
  const focused=index===undefined ? undefined : pictures[index]
  const step=(delta:number)=>setIndex(i=>i===undefined?undefined:(i+delta+pictures.length)%pictures.length)
  return <><div className="import-contact" data-testid="import-contact" data-frames={pictures.length}
    data-wide={layout.stacked} style={layout.composition}>
    {pictures.map((preview, index) => {
      const image=<img key={index} src={"data:image/jpeg;base64," + preview.jpeg} alt={preview.name} title={preview.name}
        onLoad={({currentTarget:img})=>{
          const ratio = img.naturalWidth / img.naturalHeight
          setRatios(prev=>{
            const next = [...prev]
            next[index] = ratio
            return next
          })
        }}/>
      return inspect ? <button type="button" key={index} aria-label={"Preview "+preview.name}
        aria-haspopup="dialog" onClick={()=>setIndex(index)}>{image}<Expand aria-hidden size={15}/></button> : image
    })}
  </div>
    {focused && <Modal open xl focusTitle testId="folder-viewer" title={focused.name}
      onOpenChange={open=>{if(!open)setIndex(undefined)}}
      onKeyDown={event=>{
        if(event.key!=="ArrowLeft" && event.key!=="ArrowRight")return
        event.preventDefault()
        event.stopPropagation()
        step(event.key==="ArrowLeft"?-1:1)
      }}
      footer={<div className="folder-viewer-controls">
        {pictures.length>1 && <div>
          <button aria-label="Previous preview" onClick={()=>step(-1)}><ChevronLeft size={17}/></button>
          <span role="status">{(index ?? 0)+1} of {pictures.length}</span>
          <button aria-label="Next preview" onClick={()=>step(1)}><ChevronRight size={17}/></button>
        </div>}
        <Button onClick={()=>setIndex(undefined)}>Done</Button>
      </div>}>
      <img className="folder-viewer-photo" src={"data:image/jpeg;base64,"+focused.jpeg} alt={focused.name}/>
    </Modal>}
  </>
}

// Keep the full path in the editable field. Show the source drive and leaf
// folders at rest, so long paths never push the shoot name out of view.
function SourceFolder({path, sample}: {path: string; sample: boolean}) {
  const parts = path.split("/").filter(Boolean)
  const drive = parts[0] === "Volumes" ? parts[1] : null
  const leaf = parts.at(-1)
  const project = shootTitle(path)
  const name = sample ? "Sample shoot" : project && project !== leaf ? project+" · "+leaf : leaf || path
  return <span className="source-folder" aria-hidden="true">
    <FolderOpen size={16}/>
    <strong>{name}</strong>
    {!sample && drive && drive !== name && <span>{drive}</span>}
  </span>
}

const workflowOptions = [
  ["cull", Flag, "Cull first", "Choose what to edit after reviewing flags."],
  ["preview", Columns2, "Compare AI edits", "Try three looks on your photos before editing. No training needed."],
  ["edit", Sparkles, "Cull & edit", "Flag the best frames and edit every photo."],
  ["edit_only", FolderCheck, "Edit all photos", "Apply your preset without culling."],
  ["import", Images, "Import only", "Choose what to do later."],
] as const

// WebKit stops at the first and last radio. Keep native changes within
// the group and handle only the missing boundary and jump shortcuts.
function navigateWorkflows(event: KeyboardEvent<HTMLInputElement>, index: number) {
  if (event.metaKey || event.altKey || event.ctrlKey || event.shiftKey) return
  const group = event.currentTarget.closest('[role="radiogroup"]')
  const radios = group?.querySelectorAll<HTMLInputElement>('input[type="radio"]')
  if(!radios)return
  const last = radios.length - 1
  const next = event.key === "ArrowDown" || event.key === "ArrowRight"
  const previous = event.key === "ArrowUp" || event.key === "ArrowLeft"
  const target = event.key === "Home" || (next && index === last) ? 0 :
    event.key === "End" || (previous && index === 0) ? last : null
  if (target === null) return
  const radio = radios[target]
  if (!radio || radio.matches(":disabled")) return
  event.preventDefault()
  radio.focus()
  radio.click()
}

function ProgressSteps({workflow, step}: {workflow: string; step?: string}) {
  const active = ["predict", "edit", "render"].includes(step || "") ? 2 :
    ["signals", "grouping", "rank", "pick"].includes(step || "") ? 1 : 0
  const steps = workflow === "edit_only" ? ["Import", "Edit"] :
    ["Import", "Cull", "Edit"].slice(0, workflow === "edit" ? 3 : workflow === "cull" ? 2 : 1)
  const position = Math.min(active, steps.length-1)
  return <ol className="import-steps" aria-label="Workflow progress">
    {steps.map((title, i) =>
      <li key={title} aria-current={position === i ? "step" : undefined}>
        {position > i ? <CircleCheck size={15} /> : position === i ? <LoaderCircle size={15} className="motion-safe:animate-spin" /> : <span/>}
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

// Only an exact source path counts. A similarly named folder on another
// volume is a different shoot. Recheck active imports until it is safe to open.
function useExistingShoot(folder:string, report:Inspect|null) {
  const [lookup,setLookup] = useState<{report:Inspect; unavailable?:boolean; match?:{shoot:Shoot; running:boolean}}>()
  useEffect(()=>{
    if (!folder || !report) return
    // The inspection object is unique to this scan, even after a retry
    // of the same path. Ignore matches from all earlier inspections.
    const scan=report
    let request:AbortController
    let timer:number | undefined
    let disposed=false
    let tracking=false
    async function check() {
      request = new AbortController()
      const options={signal:request.signal, cache:"no-store"} as const
      const timeout=window.setTimeout(()=>request.abort(),5000)
      try {
        const [{shoots},{items}]=await Promise.all([
          api<{shoots:Shoot[]}>("/shoots",options), api<{items:ImportTask[]}>("/imports",options),
        ])
        if (request.signal.aborted) return
        const matches=shoots.filter(s=>s.path && cleanFolder(s.path)===folder)
        const active=matches.find(s=>items.some(j=>j.shoot_id===s.id && j.status==="running"))
        const shoot=active ?? matches.find(s=>s.frame_count>0)
        setLookup({report:scan,match:shoot ? {shoot,running:!!active} : undefined})
        tracking=!!active
        if (tracking) timer=window.setTimeout(check,1800)
      } catch {
        if(disposed) return
        if(tracking) timer=window.setTimeout(check,3000)
        else setLookup({report:scan,unavailable:true})
      } finally { window.clearTimeout(timeout) }
    }
    void check()
    return ()=>{disposed=true;request.abort();window.clearTimeout(timer)}
  },[folder,report])
  const result=folder && lookup?.report===report ? lookup : undefined
  return {match:result?.match, unavailable:result?.unavailable, checking:!!folder && !result}
}

export function ImportPage() {
  const navigate = useNavigate()
  const { setText } = useStatusBar()
  const location = useLocation()
  const [path, setPath] = useState<string>(() => typeof location.state?.backupPath === "string" ? location.state.backupPath : "")
  const [name, setName] = useState("")
  const previousName = useRef("")
  const pickedPreset = useRef(false)
  const [preset, setPreset] = useState("ey")
  const [looks, setLooks] = useState<PresetInfo[]>([])
  const [trial,setTrial] = useState(false)
  const workflows = workflowOptions.filter(([id])=>id!=="preview" || trial)
  const [params] = useSearchParams()
  const [choose, setChoose] = useState(false)
  const rememberBrowse = usePickerFocus(choose)
  const [workflow, setWorkflow] = useState("cull")
  const destination = importTarget(workflow)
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
  const [confirmFolder,setConfirmFolder] = useState("")
  const scanned = report?.count && folderPath!==samplePath ? cleanFolder(folderPath) : ""
  const {match,checking,unavailable} = useExistingShoot(scanned,report)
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

  const canImport = !!inspect?.count && !checking && !match?.running && !dropError && !dropPath && !loadingSample && !choose && !busy
  useEffect(() => {
    setText(busy ? `${copy["L-ING-01"]} ${importMessage(job)}`.trim() : canImport ? "Ready to import" : "")
    return () => setText("")
  }, [busy, canImport, job, setText])

  useEffect(() => {
    const request = new AbortController()
    void Promise.all([api<{ presets: PresetInfo[]; experimental_first_edit?:boolean }>("/presets",{signal:request.signal}), welcome(request.signal).catch(()=>null)])
      .then(([payload, preferences]) => {
        if(request.signal.aborted) return
        const active = payload.presets.filter((item) => item.status === "active")
        const unique = new Map<string, PresetInfo>()
        for (const item of active) unique.set(item.id, item)
        setLooks([...unique.values()])
        setTrial(payload.experimental_first_edit===true)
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
        api<Inspect>(`/import/inspect?path=${encodeURIComponent(target)}&previews=true&large_previews=true`, {signal: controller.signal})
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

  async function start(confirmed=false) {
    if (!canImport || pending.current) return
    if (match && !confirmed) {
      setConfirmFolder(scanned)
      return
    }
    setConfirmFolder("")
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
        body: JSON.stringify({ path: path.trim(), name: name.trim() || (suggested && suggested!==folderName ? suggested : undefined), preset, workflow: workflow === "preview" ? "import" : workflow, include_pairs:includePairs && pairs>0 }),
      })
      // The Back button and a window reload can also background a job.
      leaveImport(created.job_id,workflow)
      if (request.signal.aborted) return
      setStarted(true)
      const done = await followImport(created.job_id, request.signal, setJob, setReconnecting)
      if (request.signal.aborted) return
      forgetImport(created.job_id)
      const result = done.result as ImportResult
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

  const progress = job ? Math.max(0,Math.min(99, Math.floor((job.progress || 0)*100))) : 0
  const folderName = folderPath.split("/").filter(Boolean).pop()
  const suggested = folderPath===samplePath ? folderName : shootTitle(folderPath)
  const title = name.trim() || suggested || "Shoot"
  const formats = inspect?.formats ? Object.entries(inspect.formats).map(([ext,n]) =>
    n === inspect.count ? ext : `${formatInt(n)} ${ext}`).join(" · ") : inspect?.suffix
  const willEdit = workflow === "edit_only" || workflow === "edit"
  const photoCount = inspect?.count ? formatInt(inspect.count) + (inspect.count === 1 ? " photo" : " photos") : ""
  const ignored = inspect?.excluded_jpegs || 0
  const others = (inspect?.excluded || 0) - ignored - (inspect?.unavailable ?? 0)

  if (busy || imported) return (
    <div className="studio-import import-running">
      <ContactSheet report={inspect}/>
      <div className="import-stage">
      <div className="import-heading">
        <h1>{title}</h1>
        <p>{busy ? [photoCount,formats].filter(Boolean).join(" · ") : "Import complete"}</p>
      </div>
      {busy ? <>
        <ProgressSteps workflow={workflow} step={job?.step} />
        <div role="status" className="import-progress">
          <div><span>{reconnecting ? "Reconnecting to your import…" : importMessage(job)}</span><span>{progress}%</span></div>
          <progress className="import-meter" value={progress} max={100} aria-label="Shoot progress" />
        </div>
        <div className="import-actions">
          <span>Follow progress in your library.</span>
          <Button disabled={!started} data-testid="background-import" onClick={() => navigate("/shoots")}>Continue in background <ArrowRight size={15}/></Button>
        </div>
      </> : <>
        <p className="import-receipt" role="status"><CircleCheck size={17}/>{formatInt(importCount)} {importCount === 1 ? "photo" : "photos"} imported</p>
        <details className="import-skipped">
          <summary>{formatInt(skipped.length)} {skipped.length === 1 ? "file" : "files"} skipped</summary>
          <SkippedFiles files={skipped} reasons={skipReasons}/>
        </details>
        <div className="import-actions">
          <Button variant="primary" onClick={() => navigate(`/shoots/${imported}/${destination}`)}>Open shoot</Button>
        </div>
      </>}
      </div>
    </div>
  )

  return (
    <div className="studio-import import-setup">
      <div className="import-heading">
        <div className="backup-heading">
          {inspect?.count ? <div className="shoot-title">
            <h1 title={title}><span className="sr-only">Import photos · </span>{title}</h1>
            <Pencil size={16} strokeWidth={1.7} aria-hidden="true"/>
            <input aria-label="Shoot name" autoComplete="off" disabled={choose}
              value={name} placeholder={suggested || "Shoot name"}
              onFocus={e=>{
                previousName.current=name
                e.currentTarget.select()
              }}
              onChange={e=>setName(e.target.value)}
              onKeyDown={e=>{
                if (e.nativeEvent.isComposing) return
                if (e.key!=="Escape" && e.key!=="Enter") return
                e.preventDefault()
                e.stopPropagation()
                if(e.key==="Escape") setName(previousName.current)
                e.currentTarget.blur()
              }}/>
          </div> : <h1>Import photos</h1>}
          <Backup folder={folderPath} onUsePrimary={value => {
            cancelSample()
            setIncludePairs(false)
            setInspection(null)
            if (cleanFolder(value)!==cleanFolder(folderPath)) setName("")
            setPath(value)
            setRetry(n => n + 1)
          }}/>
        </div>
        <p>{inspect?.count ? "Your originals stay in place. Review edits before export." : "Choose a folder of RAWs or JPEGs. Your originals stay in place."}</p>
      </div>
      <fieldset disabled={choose} className="import-layout">
        <div className="import-source">
          <div className="mb-2 flex items-center justify-between">
            <label htmlFor="path">Photo folder</label>
            {!inspect?.count && <button className="text-[var(--accent-tint)]" data-testid="use-sample" onClick={() => void loadSample()}>
              {loadingSample ? "Loading sample…" : "Try sample shoot"}
            </button>}
          </div>
          <div className="folder-source" data-empty={!folderPath} data-drag={drop.hover}>
            <button type="button" className="folder-choose" aria-label="Browse"
              onClick={event => {rememberBrowse(event.currentTarget); void browse()}}>
              {!folderPath && <span className="folder-prints" aria-hidden>
                <span/><span/><span/>
              </span>}
              <strong><FolderOpen size={16} strokeWidth={1.75}/>
                {choose ? "Choosing…" : folderPath ? "Browse" : drop.hover ? "Release to preview" :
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
                if (cleanFolder(e.target.value)!==cleanFolder(folderPath)) {
                  setName("")
                  setIncludePairs(false)
                }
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
                <ContactSheet key={folderPath} report={inspect} inspect/>
                <div>
                  <div className="folder-details">
                    <strong><CircleCheck size={16}/> {photoCount} found</strong>
                    <span>{[formats, ...inspect.cameras].filter(Boolean).join(" · ")}</span>
                  </div>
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
          {unavailable && <p className="mt-2 text-xs text-[var(--warn)]" role="status">Couldn’t check for earlier imports of this folder.</p>}
          {match && !dropPath && !dropError && <div className="import-match" data-testid="same-folder">
            <div><strong>{match.running ? "Already importing" : "Already in your library"}</strong>
              <span>{match.shoot.name}</span>
            </div>
            <Link to={match.running ? "/shoots" : openShoot(match.shoot)}>
              {match.running ? "View progress" : "Open existing"} <ArrowRight size={14}/>
            </Link>
          </div>}
        </div>
        <div className="import-settings">
          <div className="import-fields">
            <label>
              {willEdit ? "Editing preset" : "Preset for later"}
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
              {workflows.map(([id, Icon, title, caption], index) => (
                <label key={id}>
                  <input
                    className="sr-only"
                    type="radio"
                    name="workflow"
                    data-testid={"workflow-" + id}
                    checked={workflow === id}
                    onKeyDown={e=>navigateWorkflows(e,index)}
                    onChange={() => setWorkflow(id)}
                  />
                  <Icon size={19} strokeWidth={1.65} />
                  <span aria-hidden="true" className="choice-mark"/>
                  <strong>{title}</strong>
                  <span>{canImport && inspect.count>1 && id==="edit" ? "Flag the best frames and edit all "+photoCount+"." : caption}</span>
                </label>
              ))}
            </div>
          </div>
        </div>
      </fieldset>
      {error && <p className="mt-4 text-[13px] text-[var(--bad)]" role="alert">{error}</p>}
      <div className="import-actions">
        <span id="import-scope" data-testid="import-scope" aria-live="polite" aria-atomic="true">
          {checking ? <><LoaderCircle className="motion-safe:animate-spin" size={15}/> Checking library…</> :
            match?.running ? <><Images size={15}/> Import in progress</> :
            canImport && willEdit ? <><Sparkles size={15}/> {photoCount} will be edited</> :
            canImport && workflow==="preview" ? <><Columns2 size={15}/> {photoCount} to preview</> :
            canImport && workflow==="cull" ? <><Flag size={15}/> {photoCount} for review</> :
            canImport ? <><Images size={15}/> {photoCount} to import</> :
            <><LockKeyhole size={14}/> Originals stay local</>}
        </span>
        <Button variant="ghost" onClick={() => navigate("/shoots")}>Cancel</Button>
        <Button data-testid="start-import" aria-describedby="import-scope" variant="primary" disabled={!canImport} onClick={() => void start()}>
          {match?.running ? "Importing…" : match ? "Import again…" : workflow === "preview" ? "Import & compare" : workflow === "edit_only" ? "Import & edit all" : workflow === "edit" ? "Import, cull & edit" : workflow === "cull" ? "Import & cull" : "Import"}
        </Button>
      </div>
      {match && confirmFolder===scanned && <Modal open focusTitle title="Import this folder again?"
        onOpenChange={open=>{if(!open)setConfirmFolder("")}}
        footer={<div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={()=>setConfirmFolder("")}>Cancel</Button>
          <Button disabled={!canImport} onClick={()=>void start(true)}>Create separate shoot</Button>
          <Button variant="primary" asChild><Link to={openShoot(match.shoot)}>Open existing</Link></Button>
        </div>}>
        <p className="text-sm leading-relaxed break-words">You already imported this folder as <strong>{match.shoot.name}</strong>.
          A separate shoot will use the same originals with its own edits and previews.</p>
      </Modal>}
    </div>
  )
}
