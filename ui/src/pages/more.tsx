import { typingTarget } from "../shortcuts.tsx"
import {topics} from "../lib/settingsTopics.ts"
import { SettingsSearch } from "../components/SettingsSearch.tsx"
import { StyleSurvey } from "../edit/StyleSurvey.tsx"
import { Wipe } from "../components/Wipe.tsx"
import { AppearancePicker } from "../components/AppearancePicker.tsx"
import { CatalogPicker } from "../components/CatalogPicker.tsx"
import { choosePhotoFolder } from "../lib/folders.ts"
import { JobProgress } from "../components/JobProgress.tsx"
import { Heart, FolderOpen, CirclePlay, ChevronRight, ScanLine, ArrowLeftRight, ChevronsLeftRight, HardDrive, Info, KeyRound, ShieldCheck, SlidersHorizontal } from "lucide-react"
import { Feedback } from "../components/Feedback.tsx"
import { ProvidersTab } from "../components/PhotoCritique.tsx"
import { useEffect, useState, type ReactNode } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router-dom"

import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { Button } from "../components/ui/button.tsx"
import { Input } from "../components/ui/input.tsx"
import { copy } from "../copy.ts"
import { api, ApiError, waitJob, type Job, previewUrl, type Shoot, type Frame } from "../lib/api.ts"
import { ExportPresetsSection } from "./export-dialog.tsx"
import { formatBytes } from "../lib/format.ts"

export { ConsistencyPage } from "./consistency.tsx"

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

type TrainingSource = {path:string;revision:string;holdout:string}
type CatalogTraining = {revision:string;eligible:number;skipped:number;folders:{path:string;count:number}[]}
type ProfileValidation = {count:number;errors:Record<string,{count:number;mae:number}>}

function ProfileMetrics({validation}: {validation?:ProfileValidation}) {
  if (!validation?.count) return <p>No separate validation folder used.</p>
  return <>
    <p>Mean absolute error on {validation.count} held-out {validation.count===1?"photo":"photos"}</p>
    <dl>{Object.entries(validation.errors).map(([key,item])=><div key={key}>
      <dt>{key.replace("2012","")} · {item.count} measured</dt>
      <dd>{item.mae}{key==="Exposure2012"?" EV":key==="Temperature"?" K":""}</dd>
    </div>)}</dl>
  </>
}

type PersonalStyle = {
  training_source?:string
  finished_pairs?:number
  skipped?:number
  learning?:{enabled:boolean;examples:number;minimum:number}
  favorites?:number
  trained_rows?:number
  validation?:ProfileValidation
  previous?:{rows:number;validation?:ProfileValidation}
  active: string
  shipped_version?: string | null
  personal_ready: boolean
  personal_version?: string | null
  min_frames: number
  note: string
}

function CompareLooks({photo, options}: {photo:string; options:Preset[]}) {
  const [left,setLeft] = useState(options[0].id)
  const [right,setRight] = useState(options[1].id)
  const a = options.find(item=>item.id===left) ?? options[0]
  const b = options.find(item=>item.id===right && item.id!==a.id) ?? options.find(item=>item.id!==a.id)!
  const swap = () => {setLeft(b.id);setRight(a.id)}
  const pick = (first:boolean) => <select className="studio-input" aria-label={first?"Left preset":"Right preset"}
    value={first?a.id:b.id} onChange={event=>{
      const value = event.target.value
      if(value===(first?b.id:a.id)) swap()
      else if(first) setLeft(value)
      else setRight(value)
    }}>
    {options.map(p=><option key={p.id} value={p.id}>{p.display_name}</option>)}
  </select>
  const preview = (p:Preset) => <PhotoThumb eager src={`/engine/frames/${photo}/looks/${p.id}?v=${p.version}`} alt={p.display_name}/>
  return <section className="look-compare" aria-label="Compare presets">
    <div>{pick(true)}<Button size="sm" aria-label="Swap presets" onClick={swap}><ArrowLeftRight size={15}/></Button>{pick(false)}</div>
    <Wipe left={preview(a)} right={preview(b)} label={a.display_name}/>
    <p>Drag or use the arrow keys to compare. Double-click to center.</p>
  </section>
}

const trainingKey = "aos-personal-training"

type FavoriteList = {items:{id:string;shoot_id:string;filename:string;shoot:string;token:string}[];more:boolean}

function SavedEdits() {
  const [offset,setOffset]=useState(0)
  const [list,setList]=useState<FavoriteList>()
  const [error,setError]=useState(false)
  useEffect(()=>{
    const request=new AbortController()
    void api<FavoriteList>("/personal-style/favorites?offset="+offset,{signal:request.signal})
      .then(data=>{if(!request.signal.aborted) setList(data)})
      .catch(()=>{if(!request.signal.aborted) setError(true)})
    return ()=>request.abort()
  },[offset])
  if(error) return <p role="alert">Couldn’t load the favorites. Close and reopen this list to retry.</p>
  if(!list) return <p role="status">Loading photos…</p>
  function move(to:number) {
    setList(undefined)
    setOffset(to)
  }
  return <>
    <p>Open a photo to remove its heart. Saving it again updates the training sliders. Repeat imports count once.</p>
    <div className="favorite-grid">
      {list.items.map(item=><Link key={item.token} to={`/shoots/${item.shoot_id}/edit/${item.id}`}
        title={item.shoot+" · "+item.filename} aria-label={item.shoot+" · "+item.filename}>
        <PhotoThumb src={previewUrl(item.id)}/>
        <span>{item.filename}</span>
      </Link>)}
    </div>
    {(offset>0 || list.more) && <div className="flex items-center gap-3">
      <Button disabled={offset===0} onClick={()=>move(offset-24)}>Newer</Button>
      <span>{offset+1}–{offset+list.items.length}</span>
      <Button disabled={!list.more} onClick={()=>move(offset+24)}>Older</Button>
    </div>}
  </>
}

type ExamplePhoto = {id:string;name:string;shoot?:string}

function PresetGallery({cover,examples,choose,looks,compare}:{
  cover:string; examples:ExamplePhoto[]; choose:(id:string)=>void; looks:Preset[]; compare?:Preset[]
}) {
  const navigate=useNavigate()
  const [ratio,setRatio]=useState(1.5)
  const [original,setOriginal]=useState(false)
  const [holding,setHolding]=useState(false)
  const peeking=!!cover && (original || holding)
  useEffect(()=>{
    if(compare || !cover)return
    const release=()=>setHolding(false)
    const down=(e:KeyboardEvent)=>{
      if(e.key==="Escape"){release();setOriginal(false);return}
      if(e.key!=="\\" || e.defaultPrevented || e.isComposing || e.repeat || e.metaKey || e.ctrlKey ||
        e.altKey || typingTarget(e.target) || document.querySelector('[role="dialog"]'))return
      e.preventDefault()
      setHolding(true)
    }
    const up=(e:KeyboardEvent)=>{if(e.key==="\\" || e.code==="Backslash")release()}
    window.addEventListener("keydown",down)
    window.addEventListener("keyup",up)
    window.addEventListener("blur",release)
    return ()=>{
      release()
      setOriginal(false)
      window.removeEventListener("keydown",down)
      window.removeEventListener("keyup",up)
      window.removeEventListener("blur",release)
    }
  },[cover,compare])
  return <>
    {cover && looks.length>0 && <div className="look-source">
      {examples.length>1 && <div className="look-examples" role="group" aria-label="Preview photos">
        {examples.slice(0,10).map(item=><button key={item.id} title={item.name} aria-label={item.name} aria-pressed={cover===item.id}
          onClick={()=>choose(item.id)}>
          <PhotoThumb src={previewUrl(item.id)}/>
        </button>)}
      </div>}
      {!compare && <button type="button" className="look-original" aria-pressed={peeking} aria-label="Original" aria-keyshortcuts={"\\"}
        title="Toggle original · Hold backslash to peek" onClick={()=>setOriginal(!peeking)}>
        <ScanLine size={15}/>Original<kbd aria-hidden="true">\</kbd>
      </button>}
    </div>}
    {compare ? <CompareLooks photo={cover} options={compare}/> : <div className="mt-5 grid grid-cols-2 gap-x-4 gap-y-6 md:grid-cols-3" data-testid="starter-presets"
      data-portrait={ratio<.94} data-original={peeking}>
      {looks.map(preset=><button key={preset.id} data-testid="style-card" data-starter={preset.id} aria-label={preset.display_name}
        className="min-w-0 text-left text-[13px] font-medium hover:text-[var(--accent-tint)]"
        onClick={()=>navigate("/styles/"+preset.id,{state:{cover}})}>
        {cover && <span className="preset-frame" style={{aspectRatio:Math.min(2,Math.max(.56,ratio))}}>
          <PhotoThumb className="look-cover" src={"/engine/frames/"+cover+"/looks/"+preset.id+"?v="+preset.version}
            onNatural={({w,h})=>setRatio(w/h)}/>
          {peeking && <PhotoThumb eager className="original-cover" src={previewUrl(cover)} alt="Original"/>}
        </span>}
        <span className="block truncate rounded-md py-2">{preset.display_name}</span>
      </button>)}
    </div>}
  </>
}

export function StylesPage({setup=false}:{setup?:boolean}) {
  const navigate = useNavigate()
  const setupLocation=useLocation()
  const preferred = setupLocation.state?.cover
  const [cover, setCover] = useState("")
  const [examples, setExamples] = useState<ExamplePhoto[]>([])
  const [survey,setSurvey]=useState(false)
  const previewShoot=examples.find(item=>item.id===cover)?.shoot
  const [presets, setPresets] = useState<Preset[] | null>(null)
  const [profile, setProfile] = useState<PersonalStyle | null>(null)
  const [customName, setCustomName] = useState("My look")
  const [folder, setFolder] = useState("")
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [compare,setCompare] = useState(false)
  const [reviewFavorites,setReviewFavorites]=useState(false)
  const [profileRevision,setProfileRevision]=useState(0)
  const [finals,setFinals] = useState(false)
  const [confirmClear,setConfirmClear] = useState(false)
  const [replaceFolder,setReplaceFolder]=useState(false)
  const [training,setTraining] = useState(()=>sessionStorage.getItem(trainingKey))
  const [progress,setProgress] = useState<Job>()
  const [paused,setPaused] = useState(false)
  const [deleting,setDeleting] = useState("")
  const [loadFailed,setLoadFailed] = useState(false)

  async function chooseFolder() {
    setError(null)
    setBusy(true)
    try {
      const result = await choosePhotoFolder("training")
      if(result.path){setReplaceFolder(false);setFolder(result.path)}
    } catch {setError("Paste the folder path to continue.")}
    finally {setBusy(false)}
  }

  function load() {
    void api<PersonalStyle>("/personal-style").then(setProfile).catch(() => setError("Couldn’t read the active profile. Reload to try again."))
    if(setup) return
    void api<{shoots:Shoot[]}>("/shoots").then(async ({shoots}) => {
      const options = shoots.flatMap(s => s.cover_id ? [{id: s.cover_id, name: s.name, shoot:s.id}] : [])
      setExamples(options)
      const last = preferred || sessionStorage.getItem("aos-active-frame")
      if (last) {
        const frame = await api<Frame & {shoot_id?:string}>("/frames/"+encodeURIComponent(last)).catch(()=>null)
        if (frame && !frame.preview_only) {
          setExamples([{id:frame.id, name:frame.filename, shoot:frame.shoot_id}, ...options.filter(o=>o.id!==frame.id)])
          setCover(current=>current || frame.id)
          return
        }
      }
      setCover(current => current || options.find(o=>o.id===preferred)?.id || options[0]?.id || "")
    }).catch(()=>undefined)
    void api<{ presets: Preset[] }>("/presets").then(payload => {setPresets(payload.presets);setLoadFailed(false)}).catch(()=>setLoadFailed(true))
  }
  useEffect(load, [setup,preferred])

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

  // Leaving the page stops the poll. Returning attaches to the same job.
  useEffect(()=>{
    if (!training || paused) return
    const controller = new AbortController()
    const {signal} = controller
    function finish() {
      sessionStorage.removeItem(trainingKey)
      setTraining(null)
      setProgress(undefined)
    }
    void waitJob(training,job=>{if(!signal.aborted) setProgress(job)},signal).then(()=>{
      if(signal.aborted) return
      finish()
      setProfileRevision(value=>value+1)
      setMessage("Personal profile trained on this Mac.")
      void api<PersonalStyle>("/personal-style").then(setProfile).catch(()=>setError("Reload to check the active profile."))
    }).catch(err=>{
      if(signal.aborted) return
      if(err instanceof ApiError && (err.code==="E-JOB" || err.status===404)) {
        finish()
        setError(err.message)
      } else setPaused(true)
    })
    return ()=>controller.abort()
  },[training,paused])

  async function trainProfile(source?:TrainingSource | {source:"favorites"}) {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      const created = await api<{ job_id: string }>("/personal-style/train", { method: "POST", body: JSON.stringify(source ?? { path: folder.trim(), source: finals ? "finished" : undefined }) })
      sessionStorage.setItem(trainingKey,created.job_id)
      setReplaceFolder(false)
      setTraining(created.job_id)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Training needs raw files with Lightroom .xmp sidecars.")
    } finally {
      setBusy(false)
    }
  }

  async function switchProfile(source: "shipped" | "personal" | "previous") {
    setError(null)
    setMessage(null)
    setBusy(true)
    try {
      const next = await api<PersonalStyle>("/personal-style/activate", { method: "POST", body: JSON.stringify({ source }) })
      setProfile(next)
      setMessage("Profile saved on this Mac.")
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not switch profiles.")
    } finally {setBusy(false)}
  }

  async function changeLearning(enabled:boolean, reset=false) {
    setError(null)
    setBusy(true)
    setConfirmClear(false)
    try {
      const next = await api<PersonalStyle>("/personal-style/learning", {
        method:"POST", body:JSON.stringify({enabled,reset})
      })
      setProfile(next)
      setMessage(reset ? "Cleared learned corrections. Trained profiles are unchanged."
        : enabled ? "Learning from future exports on this Mac." : "Learning paused. Saved corrections are off.")
    } catch {setError("Couldn’t change learning. Try again.")}
    finally {setBusy(false)}
  }
  const learning=profile?.learning
  const profileSummary = <>
    <div className="profile-line">
      <p data-testid="personal-profile-status"><span>Active profile</span>
        <strong>{!profile ? "Checking…" : profile.active==="previous" ? "Previous personal" :
          profile.active==="personal" ? (profile.previous ? "Latest personal" : "Personal") : "Studio—Y default"}</strong>
      </p>
      {profile && profile.active!=="shipped" &&
        <Button data-testid="use-shipped-profile" disabled={!!training || busy} onClick={() => void switchProfile("shipped")}>Use Studio—Y default</Button>}
    </div>
    {profile?.personal_ready && <div className="profile-versions">
      {(["personal","previous"] as const).map(source=>{
        if(source==="previous" && !profile.previous) return null
        const latest=source==="personal"
        const label=latest ? (profile.previous?"Latest":"Personal profile") : "Previous"
        return <div className="profile-version" key={source}>
          <details className="profile-validation">
            <summary>{label} · {latest ? profile.trained_rows : profile.previous?.rows} training photos</summary>
            {latest && profile.training_source==="personal-finished" &&
              <p>Lightroom JPEGs · {profile.finished_pairs} color matches · {profile.skipped} skipped</p>}
            <ProfileMetrics validation={latest ? profile.validation : profile.previous?.validation}/>
          </details>
          {profile.active!==source && <Button data-testid={latest?"use-personal-profile":"use-previous-profile"}
            disabled={!!training || busy} onClick={()=>void switchProfile(source)}>
            {profile.previous ? (latest?"Use latest":"Use previous") : "Use personal profile"}
          </Button>}
        </div>
      })}
      <p>Switching profiles leaves existing edits unchanged.</p>
    </div>}
      {training && <div className="my-3">{paused ? <p role="alert">Training status unavailable. <Button onClick={()=>setPaused(false)}>Reconnect</Button></p> :
        progress ? <JobProgress job={progress}/> : <p role="status">Checking training progress…</p>}</div>}

  </>
  const profilePanel = <>
      {!setup && profileSummary}
      <section className="mt-3" data-testid="personal-ai-profile">
        <h2><FolderOpen size={17}/>Edited photos</h2>
        <div className="training-format" role="group" aria-label="Training files">
          <button disabled={busy||!!training} aria-pressed={!finals} onClick={()=>{setFinals(false);setReplaceFolder(false)}}>RAW + XMP</button>
          <button disabled={busy||!!training} aria-pressed={finals} onClick={()=>{setFinals(true);setReplaceFolder(false)}}>RAW + final JPEG</button>
        </div>
        <p className="mt-2 text-[13px] leading-relaxed text-[var(--muted)]">{finals
          ? "Choose a folder containing RAWs and matching Lightroom JPEGs. Keep the same filenames and include all metadata. Subfolders are fine."
          : "Choose a folder of RAWs with matching XMP files containing exposure or temperature edits."}</p>
        <div className="setup-folder">
        <Input aria-label="Training folder" disabled={busy || !!training} data-testid="personal-style-path" value={folder} placeholder="Folder path" onChange={(event) => {setReplaceFolder(false);setFolder(event.target.value)}} />
        <Button disabled={busy || !!training} onClick={()=>void chooseFolder()}><FolderOpen size={15}/>Choose folder</Button>
        </div>
        {profile?.personal_ready && folder.trim() && <label className="mt-2 flex items-center gap-2 text-xs">
          <input type="checkbox" checked={replaceFolder} onChange={e=>setReplaceFolder(e.target.checked)}/>Train a new version from this folder.
        </label>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="primary" data-testid="train-personal-profile" disabled={busy || !!training || !folder.trim() || !profile || (profile.personal_ready && !replaceFolder)} onClick={() => void trainProfile()}>
            {training ? "Training…" : "Train on this Mac"}
          </Button>

        </div>
      </section>
  </>
  if(setup) return <div className="setup-page" data-testid="onboarding">
    <header className="style-heading">
      <h1>Set up your style</h1>
      <p>Learn from {profile?.min_frames??8} or more edits. Training stays on this Mac.</p>
      <button className="portfolio-entry" onClick={()=>navigate("/assistant?tab=looks",{state:{onboarding:true,from:"/onboarding"+setupLocation.search}})}>
        <span><strong>Start with your portfolio</strong><small>Paste a website and choose the photos that define your look.</small></span>
        <span>Choose photos →</span>
      </button>
    </header>
    {profileSummary}
    {error && <p role="alert">{error}</p>}
    {message && <p role="status" data-testid="preset-page-message">{message}</p>}
    {profile?.personal_ready && learning && <section className="delivery-learning" aria-label="Automatic learning">
      <div>
        <label htmlFor="learn-on-delivery">Learn from my exports</label>
        <p id="learning-detail">After {learning.minimum} individual corrections to the same slider, future personal edits adapt for that camera. RAWs only, at 100% style. Stays on this Mac.</p>
      </div>
      <input id="learn-on-delivery" type="checkbox" role="switch" checked={learning.enabled}
        disabled={busy || !!training} aria-describedby="learning-detail"
        onChange={e=>void changeLearning(e.target.checked)}/>
      <div className="learning-summary">
        <span>{learning.examples} corrected {learning.examples===1?"photo":"photos"} · {profile.active==="previous"?"previous":"latest"} profile</span>
        {confirmClear ? <>
          <span>Clear corrections for all profiles?</span>
          <Button size="sm" disabled={busy} onClick={()=>void changeLearning(learning.enabled,true)}>Clear all</Button>
          <Button size="sm" onClick={()=>setConfirmClear(false)}>Cancel</Button>
        </> : <button disabled={busy||!!training} onClick={()=>setConfirmClear(true)}>Reset learning</button>}
      </div>
    </section>}
    <section className="style-favorites" aria-label="Favorite edits">
      <Heart size={17} aria-hidden="true" fill={profile?.favorites?"currentColor":"none"}/>
      <div>
        <h2>Favorite edits <span data-testid="favorite-count">{profile?.favorites??0}</span></h2>
        <p>{profile?.favorites ?
          "Train on saved tone and color sliders across shoots." :
          "Press H or click the heart in Edit to save examples of your style. Stars and flags stay separate."}</p>
      </div>
      {profile && ((profile.favorites??0)>=profile.min_frames ?
        <Button disabled={busy||!!training} onClick={()=>void trainProfile({source:"favorites"})}>
          {profile.personal_ready?"Train new version":"Train from favorites"}
        </Button> : <span className="style-count">
          <progress value={profile.favorites??0} max={profile.min_frames} aria-label="Favorite edits needed for training"/>
          {profile.min_frames-(profile.favorites??0)} more to train
        </span>)}
    </section>
    {!!profile?.favorites && <details className="saved-edits" onToggle={e=>setReviewFavorites(e.currentTarget.open)}>
      <summary>Review saved photos</summary>
      {reviewFavorites && <SavedEdits/>}
    </details>}
    <div className="setup-columns">
      <CatalogCheck key={profileRevision} disabled={busy||!!training||!profile} replace={!!profile?.personal_ready} train={trainProfile}/>
      <div>{profilePanel}</div>
    </div>
        <details className="training-help">
          <summary>My edits are only in Lightroom Classic</summary>
          <p>Choose Review training photos in the Lightroom Classic panel to train directly. To create sidecars instead, select your edited RAWs and choose Metadata → Save Metadata to File. Check for matching files such as IMG_001.ARW and IMG_001.xmp in the same folder.</p>
          <p className="mt-2">This can update existing sidecars. Back up any sidecar edits you want to keep first.</p>
        </details>
  </div>

  const surveyLooks = [...new Set([...starters,...builtin,...custom])]
  return (
    <div className="mx-auto h-full max-w-4xl overflow-auto px-4 py-6 md:px-8" data-testid="presets-page">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[28px] font-semibold leading-9">Presets</h1>
        {examples.length > 1 && <label className="ml-auto flex items-center gap-2 text-xs text-[var(--muted)]">
          Preview on
          <select className="studio-input max-w-[min(46vw,240px)]" value={cover} onChange={e=>setCover(e.target.value)}>
            {examples.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>}
        {previewShoot && surveyLooks.length>0 && <Button onClick={()=>setSurvey(true)}>Across shoot</Button>}
        {cover && active.length>1 && <Button aria-pressed={compare} onClick={()=>setCompare(!compare)}><ChevronsLeftRight size={15}/>{compare?"Show grid":"Compare"}</Button>}
        <Button variant="primary" onClick={() => navigate("/onboarding")}>Create a style</Button>
      </div>
      <p className="mt-2 max-w-2xl text-[13px] text-[var(--muted)]">{cover ? "Base looks on your photo, before AI adjustments." : "Choose a starting look or train a style from your own edits."}</p>
      {survey && previewShoot && surveyLooks.length>0 && <StyleSurvey key={cover} shoot={previewShoot} cover={cover}
        looks={surveyLooks} close={()=>setSurvey(false)}/>}
      {error && <p className="mt-3 text-[13px] text-[var(--bad)]" role="alert">{error}</p>}
      {message && <p className="mt-3 text-[13px] text-[var(--good)]" data-testid="preset-page-message">{message}</p>}
      {loadFailed && <p role="alert">Couldn’t read presets. <Button onClick={load}>Retry</Button></p>}
      {active.length === 0 && presets && <p className="mt-6">{copy["EM-PRS-01"]}</p>}
      <PresetGallery cover={cover} examples={examples} choose={setCover} looks={[...starters,...builtin]}
        compare={compare && cover && active.length>1 ? surveyLooks : undefined}/>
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
              <button className="text-left text-[13px]" onClick={() => navigate(`/styles/${preset.id}`,{state:{cover}})}>{preset.display_name}</button>
              <span className="flex flex-wrap gap-2">
                <Button size="sm" data-testid="export-preset-json" onClick={() => void exportJson(preset)}>Export JSON</Button>
                {deleting===preset.id ? <>
                  <Button size="sm" onClick={()=>setDeleting("")}>Cancel</Button>
                  <Button size="sm" variant="danger" onClick={()=>{setDeleting("");void removeCustom(preset)}}>Confirm delete</Button>
                </> : <Button size="sm" data-testid="delete-custom-preset" onClick={()=>setDeleting(preset.id)}>Delete</Button>}
              </span>
            </li>
          ))}
        </ul>
      </section>
      </details>
      <details className="studio-disclosure" open={training ? true : undefined}><summary>Personal AI profile</summary>
        {profilePanel}
      </details>
      <details className="studio-disclosure"><summary>Export presets</summary><ExportPresetsSection /></details>
    </div>
  )
}

export function StyleDetailPage() {
  const cover = useLocation().state?.cover
  const [original, showOriginal] = useState(false)
  const [compare,setCompare] = useState(false)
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
      {cover && <figure className="preset-photo">
        {compare ? <Wipe label="Original"
          left={<PhotoThumb eager src={previewUrl(cover)} alt="Original"/>}
          right={<PhotoThumb eager src={`/engine/frames/${cover}/looks/${preset.id}?v=${preset.version}`} alt={preset.display_name}/>}/> :
          <PhotoThumb eager src={original ? previewUrl(cover) : `/engine/frames/${cover}/looks/${preset.id}?v=${preset.version}`}/>}
        <figcaption>
          <span>{compare?"Original · "+preset.display_name:original?"Original":"Base look"}</span>
          {!compare && <button aria-pressed={original} onClick={()=>showOriginal(v=>!v)}>{original?"Show preset":"Show original"}</button>}
          <button aria-pressed={compare} onClick={()=>setCompare(v=>!v)}>
            <ChevronsLeftRight size={15}/>{compare?"Done":"Compare"}
          </button>
        </figcaption>
      </figure>}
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
          <p className="text-[12px] text-[var(--muted)]">Version 1.5.8</p>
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
  const location=useLocation()
  const requested=new URLSearchParams(location.search).get("section")
  const initial=topics.find(([name])=>name===requested)?.[0] ?? "General"
  // A second Quick Open from Settings replaces the same history entry.
  return <SettingsPanel key={location.key} initial={initial}/>
}

function SettingsPanel({initial}:{initial:typeof topics[number][0]}) {
  const [tab, setTab] = useState<typeof topics[number][0]>(initial)
  const [info, setInfo] = useState<{ data_location: string; preview_cache_bytes: number; free_bytes?: number; linear_cache_bytes?: number; working_limit_bytes?: number; app: string; engine: string; models: { id: string; version: string }[]; pairing_target: number; blinkfix_enabled?: boolean } | null>(null)
  const [confirm, setConfirm] = useState<"linear" | "all" | null>(null)
  const [clearing, setClearing] = useState(false)
  const [storageError, setStorageError] = useState("")
  const [cleared, setCleared] = useState<string | null>(null)

  const [failed,setFailed] = useState(false)
  const [attempt,retry] = useState(0)
  const [saving,setSaving] = useState(false)
  const [saveError,setSaveError] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    api<NonNullable<typeof info>>("/settings", {signal:request.signal,cache:"no-store"})
      .then(value=>{if (!request.signal.aborted) setInfo(value)})
      .catch(()=>{if (!request.signal.aborted) setFailed(true)})
    return ()=>request.abort()
  }, [attempt])

  const tabs = [["General",SlidersHorizontal],["Storage",HardDrive],["Privacy",ShieldCheck],["Providers",KeyRound],["About",Info]] as const
  return (
    <div className="prefs">
      <div className="prefs-heading">
        <h1>Settings</h1>
        <SettingsSearch select={item=>{setTab(item);if(!clearing)setConfirm(null)}}/>
      </div>
      <div className="prefs-grid">
      <nav aria-label="Settings sections" onKeyDown={event=>{
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
        const buttons=Array.from(event.currentTarget.querySelectorAll("button"))
        const index=buttons.indexOf(event.target as HTMLButtonElement)
        const move=event.key==="ArrowDown"||event.key==="ArrowRight" ? 1 :
          event.key==="ArrowUp"||event.key==="ArrowLeft" ? -1 : 0
        if (index<0 || (!move && event.key!=="Home" && event.key!=="End")) return
        event.preventDefault()
        const target=buttons[event.key==="Home"?0:event.key==="End"?buttons.length-1:(index+move+buttons.length)%buttons.length]
        target.focus()
        target.click()
      }}>
        {tabs.map(([item,Icon]) => (
          <button key={item} aria-pressed={tab===item} onClick={()=>{
            setTab(item)
            if(!clearing) setConfirm(null)
          }}><Icon size={16}/>{item}</button>
        ))}
      </nav>
      <section aria-label={tab} className="prefs-body">
      {failed && <div role="alert">Couldn’t read local settings. <Button size="sm" onClick={()=>{setFailed(false);retry(n=>n+1)}}>Retry</Button></div>}
      {!failed && !info && tab!=="Privacy" && tab!=="Providers" && <p role="status">Reading settings…</p>}
      {tab === "General" && <AppearancePicker />}
      {tab === "General" && info && (
        <div className="prefs-options">
          <label className="prefs-toggle">
            <span><strong>Fix blinks</strong>Use open eyes from the same burst. Your original stays untouched.</span>
            <input data-testid="blinkfix-enabled" type="checkbox" disabled={saving}
              checked={Boolean(info.blinkfix_enabled)}
              onChange={async event => {
                const enabled = event.target.checked
                setSaving(true)
                setSaveError(false)
                try {
                  const result = await api<{blinkfix_enabled:boolean}>("/settings", {method:"PUT",body:JSON.stringify({blinkfix_enabled:enabled})})
                  setInfo(current => current && {...current,blinkfix_enabled:result.blinkfix_enabled})
                } catch {setSaveError(true)}
                finally {setSaving(false)}
              }}
            />
          </label>
          {saving && <p role="status">Saving…</p>}
          {saveError && <p role="alert">Couldn’t save the blink setting. Try again.</p>}
          <button className="prefs-summary" onClick={()=>setTab("Storage")}><HardDrive size={18}/>
            <span><strong>Local storage</strong>{formatBytes(info.preview_cache_bytes ?? 0)} in working files and previews</span>
            <ChevronRight size={17} aria-hidden="true"/>
          </button>
        </div>
      )}
      {tab === "General" && <div className="welcome-replay">
        <Link to="/welcome"><CirclePlay size={16} aria-hidden="true"/>Replay welcome tour</Link>
        <Feedback/>
      </div>}
      {tab === "Storage" && info && (
        <div className="space-y-3 text-[13px]">
          <div className="rounded-xl border border-[var(--line)] p-5">
            <h2 className="text-sm font-medium">Local storage</h2>
            <p className="num mt-2 text-2xl">{info.free_bytes == null ? "—" : formatBytes(info.free_bytes)} available</p>
            <p className="mt-1 break-all text-xs text-[var(--muted)]">{info.data_location}</p>
            <div className="my-5 flex h-1.5 overflow-hidden rounded-full bg-[var(--line)]" aria-hidden>
              <div className="bg-[var(--accent-tint)]" style={{width: (info.linear_cache_bytes ?? 0) * 100 / Math.max(1, info.preview_cache_bytes) + "%"}} />
            </div>
            <div className="flex justify-between gap-2"><span>Working files</span><span className="num">{formatBytes(info.linear_cache_bytes ?? 0)}</span></div>
            <div className="mt-2 flex justify-between gap-2"><span>Thumbnails and edit previews</span><span className="num">{formatBytes(Math.max(0, info.preview_cache_bytes - (info.linear_cache_bytes ?? 0)))}</span></div>
          </div>
          <p className="text-[var(--muted)]">{info.working_limit_bytes ? `Studio—Y Photo stops saving new working files at ${formatBytes(info.working_limit_bytes)}. ` : ""}Clear working files to keep previews available. Clearing the entire cache also removes previews. Reconnect originals to rebuild them.</p>
          {!confirm ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={clearing || !info.linear_cache_bytes} onClick={() => setConfirm("linear")}>Clear working files</Button>
              <Button variant="ghost" disabled={clearing || !info.preview_cache_bytes} onClick={() => setConfirm("all")}>Clear preview cache</Button>
            </div>
          ) : (
            <div className="rounded border border-[var(--line)] p-3">
              <strong>Recover up to {formatBytes(confirm === "linear" ? info.linear_cache_bytes ?? 0 : info.preview_cache_bytes)}</strong>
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
                    setInfo(null)
                    retry(n=>n+1)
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

        </div>
      )}
      {tab === "Storage" && cleared && <p role="status" className="mt-3 text-[var(--good)]">{cleared}</p>}
      {tab === "Privacy" && (
        <div className="mt-4 max-w-xl space-y-2" data-testid="privacy">
          <h2>Photo privacy</h2>
          <p className="text-[15px]">{copy["P-PRIV-01"]}</p>
          <p className="text-[13px] text-[var(--muted)]">{copy["P-PRIV-01b"]}</p>
          <button className="prefs-summary" onClick={()=>setTab("Providers")}><KeyRound size={18}/><span><strong>Optional photo critique</strong>Review a single preview before you share it.</span><span>Providers</span></button>
        </div>
      )}
      {tab === "Providers" && <ProvidersTab />}
      {tab === "About" && info && <div className="prefs-about">
        <header><img src="/favicon.svg" width="88" height="88" alt=""/>
          <div><h2>Studio—Y Photo</h2><p data-testid="about-open-source">Studio—Y Photo is open source.</p></div>
        </header>
        <dl className="mt-4 space-y-2 text-[13px]">
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Version</dt><dd className="num">{info.app}</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Engine</dt><dd className="num">{info.engine}</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>License</dt><dd>MIT</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Platform</dt><dd>Mac, Apple Silicon</dd></div>
          <div className="flex justify-between border-b border-[var(--line)] py-2"><dt>Models</dt><dd className="num text-right">{info.models.map((model) => `${model.id} ${model.version}`).join(", ")}</dd></div>
        </dl>
      </div>}
      </section>
      </div>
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

export function OnboardingPage() {
  return <StylesPage setup/>
}

function CatalogCheck({disabled,replace,train}:{disabled:boolean;replace:boolean;train:(source:TrainingSource)=>Promise<void>}) {
  const [options,setOptions]=useState<CatalogTraining>()
  const [holdout,setHoldout]=useState("")
  const [confirm,setConfirm]=useState(false)
  const count=(options?.eligible??0)-(options?.folders.find(row=>row.path===holdout)?.count??0)
  async function review(){
    setBusy(true)
    setError("")
    setHoldout("")
    setConfirm(false)
    try{setOptions(await api<CatalogTraining>("/personal-style/catalog",{method:"POST",body:JSON.stringify({path:catalog.trim()})}))}
    catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  const [catalog,setCatalog] = useState("")
  const [working,setBusy] = useState(false)
  const [browsing,setBrowsing] = useState(false)
  const busy = working || browsing || disabled
  const [report,setReport] = useState<Inventory>()
  const [grade,setGrade] = useState("")
  const [error,setError] = useState("")
  async function scan(grading=false) {
    if(!catalog.trim() || busy) return
    setBusy(true)
    setError("")
    setGrade("")
    try {
      const request = {method:"POST",body:JSON.stringify({catalog:catalog.trim()})}
      if(grading) {
        const data = await api<{grade:string;inventory:Inventory}>("/presets/train",request)
        setGrade(data.grade)
        setReport(data.inventory)
      } else setReport(await api<Inventory>("/inventory",request))
    } catch(err) {setError(err instanceof Error?err.message:copy["EM-CAT-01"])}
    finally {setBusy(false)}
  }
  return <aside>
    <h2><ScanLine size={17}/>Lightroom Classic</h2>
    <p>Close Lightroom and select a .lrcat file. Studio—Y Photo reads the edits and checks for local originals.</p>
    <form onSubmit={e=>{e.preventDefault();void review()}}>
      <div className="setup-folder">
      <Input aria-label="Lightroom catalog path" data-testid="catalog-path" disabled={busy} value={catalog}
        onChange={e=>{setCatalog(e.target.value);setOptions(undefined);setReport(undefined);setError("");setGrade("")}} placeholder="Path to a .lrcat file"/>
      <CatalogPicker busy={busy} setBrowsing={setBrowsing} onError={setError}
        onPick={path=>{setCatalog(path);setOptions(undefined);setReport(undefined);setError("");setGrade("")}}/>
      </div>
      <div className="style-commands">
        <Button type="submit" variant="primary" disabled={!catalog.trim()||busy}>Review training photos</Button>
        <Button type="button" variant="ghost" disabled={busy||!catalog.trim()} onClick={()=>void scan()}>{browsing?"Choosing…":working?"Checking…":report?"Check again":"Check catalog"}</Button>
      </div>
    </form>
    {options && <div className="catalog-fit space-y-3">
      <p role="status">{options.eligible} eligible RAWs · {options.skipped} skipped</p>
      {options.folders.length>1 && <label>Validation folder
        <select className="studio-input mt-1 w-full" value={holdout} disabled={busy} onChange={e=>{setHoldout(e.target.value);setConfirm(false)}}>
          <option value="">Use all folders for training</option>
          {options.folders.map(row=><option key={row.path} title={row.path} value={row.path}>{row.path.split("/").slice(-2).join("/")} ({row.count})</option>)}
        </select>
      </label>}
      <p>{count} training candidates. At least eight distinct RAWs are required. {holdout?"The validation folder stays out of training.":"Only edited master photos are considered."}</p>
      <details><summary>Review source folders</summary>{options.folders.map(row=><p key={row.path}>{row.path} · {row.count}</p>)}</details>
      {count>=8 && <label className="flex items-center gap-2"><input type="checkbox" checked={confirm} disabled={busy} onChange={e=>setConfirm(e.target.checked)}/>
        {replace?"Train a new version from these edits.":"Use these photos for local training."}</label>}
      <Button disabled={busy||count<8||!confirm} variant="primary" onClick={()=>{setConfirm(false);void train({path:catalog.trim(),revision:options.revision,holdout})}}>Train from catalog</Button>
    </div>}
    {error && <p role="alert" data-testid="onboard-error">{error}</p>}
    {report && <section data-testid="inventory">
      <dl>{Object.entries({
        "Hand-edited": report.edit_types.hand, "Third-party AI": report.edit_types.third_party_ai,
        "Untouched": report.edit_types.untouched, "Shoots": report.shoots,
        "Originals online": report.originals.online, "Smart previews": report.originals.offline_smart_preview,
        "Missing originals": report.originals.missing, "Pairing rate": Math.round(report.pairing.rate*100)+"%",
      }).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      <details><summary>Catalog details</summary>
        <p>{report.by_body.length} cameras · {report.by_lens.length} lenses · {report.by_year.length} years · {report.by_process_version.length} process versions</p>
      </details>
      {(report.originals.missing>0 || report.originals.offline_smart_preview>0) && <div data-testid="w-off-01">
        <p>Reconnect offline volumes, then check again.</p>
        {report.volumes.map(v=><p key={v.name}>{v.name} · {v.status}</p>)}
      </div>}
      {report.pairing_below_target && <p data-testid="pairing-warning">{report.pairing.paired} of {report.pairing.edits} edits paired with originals.</p>}
      {report.edit_types.hand<20 ? <p>Catalog grading requires 20 hand-edited photos.</p> :
        grade ? <p role="status">Catalog grade · {grade}</p> :
        <Button disabled={busy} onClick={()=>void scan(true)}>Grade catalog</Button>}
    </section>}
  </aside>
}

export function KickstartPage() {
  const { shootId = "" } = useParams()
  return <SamplePhotos shootId={shootId} key={shootId}/>
}
function SamplePhotos({shootId}:{shootId:string}) {
  const [report, setReport] = useState<{ frames: { frame_id: string; filename: string; status: string }[]; note: string | null; edited: number; count: number } | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  const [busy,setBusy] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    void api<NonNullable<typeof report>>(`/shoots/${shootId}/kickstart`,{signal:request.signal})
      .then(value=>{if(!request.signal.aborted)setReport(value)})
      .catch(()=>{if(!request.signal.aborted)setMessage("Couldn’t load photos for this shoot.")})
    return ()=>request.abort()
  }, [shootId])

  return (
    <div className="mx-auto max-w-4xl px-4 py-6" data-testid="kickstart">
      <h1 className="text-[28px] font-semibold leading-9">Kickstart</h1>
      <p>Adjust representative photos in Edit, then apply those corrections across the shoot.</p>
      {report?.note === "EM-KS-01" && <p data-testid="kickstart-short">{copy["EM-KS-01"]}</p>}
      <div className="seed-status">
        {report ? <strong>{report.edited??0} of {report.count} edited</strong> : !message && <span>Finding photos…</span>}
        <Button variant="primary" disabled={busy || !report?.edited}
          onClick={() => {
            setBusy(true)
            setMessage(null)
            void api(`/shoots/${shootId}/kickstart/apply`, { method: "POST" })
              .then(() => setMessage("Applied to the rest of the shoot."))
              .catch((err: Error) => setMessage(err.message))
              .finally(()=>setBusy(false))
          }}>
          {busy?"Applying…":"Apply to shoot"}
        </Button>
      </div>
      {message && <p role="status">{message}</p>}
      <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
        {report?.frames.map((frame) => (
          <Link key={frame.frame_id} className="seed-photo" to={`/shoots/${shootId}/edit/${frame.frame_id}`}>
            <PhotoThumb src={previewUrl(frame.frame_id)} />
            <div className="px-2 py-1.5 text-[12px]">
              <div className="truncate">{frame.filename}</div>
              <div className="text-[var(--muted)]">{frame.status === "edited" ? "Edited" : frame.status === "applied_to_shoot" ? "Applied to shoot" : "Not started"}</div>
            </div>
          </Link>
        ))}
      </div>
    </div>
  )
}

type Constraints = {
  base:Record<string,unknown>
  seed_ids:string[]
  locks:Record<string,{mode:string}>
}
const toneControls = ["Exposure2012","Contrast2012","Highlights2012","Shadows2012","Whites2012","Blacks2012",
  "Temperature","Tint","Vibrance","Saturation","Texture","Clarity2012"]

export function BeforePage() {
  const { shootId = "" } = useParams()
  return <LockEditor key={shootId} shootId={shootId}/>
}

function LockEditor({shootId}:{shootId:string}) {
  const [stored,setStored] = useState<Constraints>()
  const [locks,setLocks] = useState<Constraints["locks"]>({})
  const [phase,setPhase] = useState<"reading"|"failed"|"ready"|"saving"|"saved"|"error">("reading")
  const path = `/shoots/${shootId}/constraints`
  useEffect(()=>{
    const request = new AbortController()
    api<Constraints>(path,{signal:request.signal}).then(data=>{
      if(request.signal.aborted)return
      setStored(data)
      setLocks(data.locks)
      setPhase("ready")
    }).catch(()=>{if(!request.signal.aborted)setPhase("failed")})
    return ()=>request.abort()
  },[path])
  async function save() {
    if(!stored || phase==="saving")return
    setPhase("saving")
    try {
      const data = await api<Constraints>(path,{method:"PUT",body:JSON.stringify({...stored,locks})})
      setStored(data)
      setLocks(data.locks)
      setPhase("saved")
    } catch {setPhase("error")}
  }
  return <div className="utility-page" data-testid="before-ai">
    <h1>Before AI</h1>
    <h2>Base adjustments</h2>
    {stored ? <p>{Object.keys(stored.base).length ? "Custom base for this shoot" : copy["EM-PRE-01"]}</p> :
      phase==="failed" ? <p role="alert">Couldn’t read this shoot’s settings.</p> : <p role="status">Reading settings…</p>}
    <h2>Manual locks</h2>
    <p>Skip scene adjustments for these sliders on the next AI edit.</p>
    <fieldset disabled={!stored || phase==="saving"} className="lock-grid" aria-label="Slider locks">
      {toneControls.map(name=>{
        const rule=locks[name]
        const otherRule=!!rule && rule.mode!=="lock"
        return <label key={name}>
          <input type="checkbox" checked={rule?.mode==="lock"} disabled={otherRule}
            onChange={event=>{
              const next={...locks}
              if(event.target.checked)next[name]={mode:"lock"}
              else delete next[name]
              setLocks(next)
              setPhase("ready")
            }}/>
          {name.replace("2012","")}{otherRule && " (limited)"}
        </label>
      })}
    </fieldset>
    <div className="seed-status">
      <Button variant="primary" disabled={!stored || phase==="saving" || locks===stored.locks} onClick={()=>void save()}>
        {phase==="saving"?"Saving…":"Save locks"}
      </Button>
      {phase==="saved" && <span role="status">Locks saved for the next edit.</span>}
      {phase==="error" && <span role="alert">Couldn’t save. Try again.</span>}
      <Link to={`/shoots/${shootId}/kickstart`}>Review sample photos</Link>
    </div>
  </div>
}
