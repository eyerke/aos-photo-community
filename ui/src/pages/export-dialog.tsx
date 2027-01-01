import { readPreference, storePreference } from "../lib/library.ts"
import { usePickerFocus } from "../lib/usePickerFocus.ts"
import { AddToPhotos } from "../components/AddToPhotos.tsx"
import { invoke, isTauri } from "@tauri-apps/api/core"
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"

import { Button } from "../components/ui/button.tsx"
import { Input } from "../components/ui/input.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { ChevronLeft, ChevronRight, CircleCheck, Copy, FolderOpen, GalleryHorizontalEnd, ScanEye, Share } from "lucide-react"
import { SocialFraming, type Framing } from "./social-framing.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { api, ApiError, previewUrl, type Frame } from "../lib/api.ts"

export type ExportPreset = {
  id: string
  name: string
  format: string
  icc?: "srgb" | "display-p3" | null
  quality: number | null
  long_edge: number | null
  short_edge?: number | null
  percent?: number | null
  allow_upscale?: boolean
  resize_mode?: string
  sharpen: string | number
  xmp: boolean
  aspect?: string | null
  builtin?: boolean
}

const publicationFields = [
  ["creator", "Creator", 256], ["rights", "Copyright", 512],
  ["title", "Title", 256], ["city", "City", 128],
  ["caption", "Caption", 4000], ["keywords", "Keywords", 2048],
] as const

type StorageInfo = { free_bytes: number | null; reserve_bytes: number }

type DeliveryJob = {
  job_id: string
  finder?: boolean
  status: string
  progress: number
  message?: string
  completed: number
  total: number
  current_filename: string
  preset_name: string
  output_folder: string
  file_count: number
  result?: {
    output_folder?: string
    file_count?: number
    count?: number
    gallery?: string
    gallery_error?: string
    low_space?: boolean
    files?: string[]
    sizes?: (number | null)[]
    identities?: unknown[]
    skipped?: { filename?: string; frame_id: string; preset: string; error: string }[]
    remaining?: [string, string, string | null][]
    interrupted?: boolean
    cancelled?: boolean
  }
}

type PreviousDelivery = {
  job_id: string
  remaining: number
  frame_ids: string[]
  saved: number
  interrupted?: boolean
  presets?: string[]
  output_folder?: string
}

const PLACEMENTS = ["Bottom Right", "Bottom Left", "Bottom Center", "Center"] as const
const SHARPEN = ["Preset", "Off", "Low", "Standard", "High"] as const
const RESIZE_MODES = [
  { id: "none", label: "Use preset" },
  { id: "long_edge", label: "Long edge" },
  { id: "short_edge", label: "Short edge" },
  { id: "percent", label: "Percent" },
] as const

const PRESET_TEST: Record<string, string> = {
  print: "export-preset-print",
  web: "export-preset-web",
  social: "export-preset-social",
  archive: "export-preset-archive",
  xmp: "export-preset-xmp",
}

function safeToken(value: string) {
  const text = (value || "").trim().replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^[-._]+|[-._]+$/g, "")
  return text || "photo"
}

function previewFilename(
  template: string,
  vars: { original: string; shoot: string; seq: number; date: string; rating: number | string; preset: string },
) {
  const chosen = template || "{original}"
  const seq = Math.max(0, vars.seq)
  let stem = chosen.replace(/\{seq(?::0?(\d+)d)?\}/g, (_all, width) => (width ? String(seq).padStart(Math.min(12, Number(width)), "0") : String(seq)))
  const original = vars.original.replace(/\.[^.]+$/, "")
  const values: Record<string, string> = {
    "{original}": safeToken(original),
    "{shoot}": safeToken(vars.shoot),
    "{date}": safeToken(vars.date),
    "{rating}": safeToken(String(vars.rating ?? 0)),
    "{preset}": safeToken(vars.preset),
    "{seq4}": String(seq).padStart(4, "0"),
    "{seq3}": String(seq).padStart(3, "0"),
  }
  for (const [key, value] of Object.entries(values)) stem = stem.split(key).join(value)
  return safeToken(stem.replace(/__/g, "_"))
}

function describePreset(item: ExportPreset, size?: string) {
  if (item.format === "xmp") return "Separate files with edits and ratings"
  const edge = item.percent ? `${item.percent}%` : item.long_edge ? `${item.long_edge} px long edge` : item.short_edge ? `${item.short_edge} px short edge` : "Full size"
  const quality = item.format === "tiff" ? "16-bit TIFF" : `JPEG ${item.quality}`
  const extra = [item.sharpen && item.sharpen !== "off" && item.sharpen !== 0 ? "Screen sharpen" : "", item.aspect ? item.aspect : "", item.xmp ? "with XMP" : ""]
    .filter(Boolean)
    .join(" · ")
  const profile = item.icc === "display-p3" ? "Display P3" : "sRGB"
  return [quality + ", " + profile, size || (item.builtin && item.long_edge ? item.long_edge + " px" : edge), extra].filter(Boolean).join(" · ")
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  const unit = bytes >= 1024 ** 3 ? 3 : bytes >= 1024 ** 2 ? 2 : 1
  return `${(bytes / 1024 ** unit).toFixed(1)} ${["B", "KB", "MB", "GB"][unit]}`
}

function SavedImage({ jobId, index, name }: {jobId:string; index:number; name:string}) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading")
  return <div className="relative grid h-[min(42vh,420px)] min-h-0 place-items-center overflow-hidden rounded-md bg-black/40">
    {state === "loading" && <p className="absolute text-xs" role="status">Reading saved image…</p>}
    {state === "failed" ? <p role="alert" className="p-4 text-xs text-[var(--warn)]">Preview unavailable. Check the exported files in the destination folder.</p> :
      <img data-testid="saved-image" alt={name} src={`/engine/export/delivery/jobs/${jobId}/preview/${index}`}
        className="absolute size-full object-contain" onLoad={()=>setState("ready")} onError={()=>setState("failed")}/>}
  </div>
}

function MacImageActions({job,index}:{job:string;index:number}) {
  const [opening,setOpening]=useState<"finder"|"preview"|null>(null)
  const [error,setError]=useState("")
  async function openImage(action:"finder"|"preview"){
    if(opening)return
    setOpening(action)
    setError("")
    try{
      await api(`/export/delivery/jobs/${job}/image/${index}/${action}`,{method:"POST"})
    }catch(e){
      setError(e instanceof Error ? e.message : "Check the saved file and try again.")
    }finally{setOpening(null)}
  }
  return <div role="group" aria-label="Selected image" className="mt-2 flex flex-wrap items-center gap-1 text-xs">
    <Button size="sm" variant="ghost" aria-disabled={!!opening} className="aria-disabled:opacity-50"
      onClick={e=>{e.currentTarget.focus({preventScroll:true});void openImage("preview")}}>
      <ScanEye size={14} aria-hidden/>{opening==="preview"?"Opening…":"Open in Preview"}
    </Button>
    <Button size="sm" variant="ghost" aria-disabled={!!opening} className="aria-disabled:opacity-50"
      onClick={e=>{e.currentTarget.focus({preventScroll:true});void openImage("finder")}}>
      <FolderOpen size={14} aria-hidden/>{opening==="finder"?"Revealing…":"Reveal in Finder"}
    </Button>
    {error && <p className="w-full text-[var(--warn)]" role="alert">{error}</p>}
  </div>
}

const receiptPageSize = 50
const emptyReceiptFiles: string[] = []

function DeliveryReceipt({ job, frames, shoot, escapeRef }: {
  job: DeliveryJob; frames: string[]; shoot: string; escapeRef: {current:(()=>void)|null}
}) {
  const files = job.result?.files ?? emptyReceiptFiles
  const sizes = job.result?.sizes
  const bytes = useMemo(() => sizes?.reduce<number>((total, size) => total + (size ?? 0), 0) ?? 0, [sizes])
  const [query, setQuery] = useState("")
  const [start, setStart] = useState(0)
  const [active, setActive] = useState<number | null>(null)
  const viewer = useRef<HTMLElement>(null)
  const restore = useRef<number|null>(null)
  const list = useRef<HTMLUListElement>(null)
  const canPreview = job.result?.identities?.length === files.length
  const rows = useMemo(() => {
    const prefix = job.output_folder + "/"
    const term = query.trim().toLowerCase()
    return files.flatMap((file,index)=>{
      const label = file.startsWith(prefix) ? file.slice(prefix.length) : file.split("/").pop() || file
      return label.toLowerCase().includes(term)
        ? [{index,label,preview:canPreview && /\.(jpe?g|tiff?)$/i.test(file)}] : []
    })
  },[files,canPreview,job.output_folder,query])
  const {images, positions} = useMemo(() => {
    const images = rows.filter(row=>row.preview)
    return {images, positions:new Map(images.map((row,i)=>[row.index,i]))}
  }, [rows])
  const position = active === null ? -1 : positions.get(active) ?? -1
  const name = images[position]?.label ?? ""
  useLayoutEffect(()=>{
    if(active===null){
      if(restore.current!==null){
        list.current?.querySelector<HTMLButtonElement>(`[data-entry="${restore.current}"]`)?.focus()
        restore.current=null
      }
      return
    }
    viewer.current?.querySelector("button")?.focus()
    escapeRef.current=()=>{
      restore.current=active
      setStart(Math.floor(rows.findIndex(row=>row.index===active)/receiptPageSize)*receiptPageSize)
      setActive(null)
    }
    return ()=>{escapeRef.current=null}
  },[active,escapeRef,rows])
  return <>
    <div className="flex items-center gap-4 py-3">
      <div className="hidden shrink-0 gap-1 sm:flex">
        {frames.slice(0, 3).map(id => <div key={id} className="size-16 overflow-hidden rounded-md bg-black/40">
          <PhotoThumb src={previewUrl(id)} className="size-full" />
        </div>)}
      </div>
      <div className="min-w-0">
        <h3 className="truncate text-base font-medium tracking-tight text-[var(--ink)]">{shoot}</h3>
        <p role="status" className="mt-1 flex items-center gap-1.5 text-xs text-[var(--accent-tint)]" data-testid="export-summary">
          <CircleCheck size={15} aria-hidden />{job.file_count} {job.file_count === 1 ? "file" : "files"} · {bytes ? formatSize(bytes) : "Saved"}
        </p>
      </div>
    </div>
    {job.result?.gallery && <div data-testid="gallery-receipt" className="delivery-gallery">
      <GalleryHorizontalEnd size={19} aria-hidden />
      <div><strong>Gallery.html is ready</strong><p>Keep Gallery.html and the JPEGs together. Open a returned list in Proof sheet → Client favorites.</p></div>
    </div>}
    {job.result?.gallery_error && <p role="alert" className="text-[var(--warn)]">JPEGs saved. Gallery unavailable. {job.result.gallery_error}</p>}
    {active !== null && position >= 0 ? <section ref={viewer} aria-label="Saved image preview" className="mb-3"
      onKeyDown={event=>{
        if(event.metaKey || event.altKey || event.ctrlKey) return
        if(event.key!=="ArrowLeft" && event.key!=="ArrowRight") return
        event.preventDefault()
        event.stopPropagation()
        const next=images[position+(event.key==="ArrowLeft"?-1:1)]
        if(next) setActive(next.index)
      }}>
      <SavedImage key={active} jobId={job.job_id} index={active} name={name}/>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <Button size="sm" onClick={()=>escapeRef.current?.()}>Back to files</Button>
        <span className="order-first w-full truncate sm:order-none sm:min-w-0 sm:flex-1" title={name} aria-live="polite">{name}</span>
        {images.length > 1 && <div className="flex items-center gap-2">
          <Button size="sm" disabled={position===0} onClick={()=>setActive(images[position-1].index)}>Previous</Button>
          <span className="num">{position+1} / {images.length}</span>
          <Button size="sm" disabled={position===images.length-1} onClick={()=>setActive(images[position+1].index)}>Next</Button>
        </div>}
      </div>
      {job.finder && <MacImageActions key={"mac-"+active} job={job.job_id} index={active}/>}
      <p className="mt-2 text-xs text-[var(--muted)]">Scaled from the saved file with its embedded color profile.</p>
    </section> : <>
      {files.length>12 && <div className="flex flex-wrap items-center gap-2 text-xs">
        <Input type="search" className="min-w-36 flex-1" aria-label="Find exported files" placeholder="Find a file or preset folder"
          value={query} onChange={event=>{setQuery(event.target.value);setStart(0)}}/>
        <div className="flex items-center gap-2">
          {rows.length>receiptPageSize && <Button size="sm" variant="ghost" disabled={!start} onClick={()=>setStart(start-receiptPageSize)} aria-label="Previous files"><ChevronLeft size={16}/></Button>}
          <span role="status" className="num">{rows.length>receiptPageSize
            ? `${start+1}–${Math.min(start+receiptPageSize,rows.length)} of ${rows.length}`
            : `${rows.length} ${rows.length===1?"file":"files"}`}</span>
          {rows.length>receiptPageSize && <Button size="sm" variant="ghost" disabled={start+receiptPageSize>=rows.length} onClick={()=>setStart(start+receiptPageSize)} aria-label="Next files"><ChevronRight size={16}/></Button>}
        </div>
      </div>}
      {!rows.length && <p className="py-4 text-center text-xs">No matching files. <button className="underline" onClick={()=>setQuery("")}>Clear search</button></p>}
      <ul ref={list} key={start+"-"+query} aria-label="Exported files" className="my-3 max-h-56 divide-y divide-[var(--line)] overflow-auto border-y border-[var(--line)] text-xs">
        {rows.slice(start,start+receiptPageSize).map(({index,label,preview})=>
          <li className="flex items-center gap-2 py-2.5 sm:gap-3" key={index}>
            <span className="w-10 shrink-0 rounded bg-white/5 py-1 text-center text-[10px] font-semibold tracking-wide">{label.split(".").pop()?.toUpperCase()}</span>
            <span className="min-w-0 flex-1 truncate text-[var(--ink)]" title={label}>{label}</span>
            {preview && <Button size="sm" variant="ghost" data-entry={index} aria-label={`Preview ${label}`} onClick={()=>setActive(index)}>Preview</Button>}
            <span className="num hidden shrink-0 sm:inline">{sizes?.[index] != null ? formatSize(sizes?.[index]) : ""}</span>
          </li>)}
      </ul>
    </>}
    <details className="text-xs">
      <summary className="cursor-pointer">Folder location</summary>
      <p className="mt-2 select-all break-all">{job.output_folder}</p>
    </details>
  </>
}

// Only a successful delivery can offer repeat settings. Do not retain a
// shoot, destination, template, client details, watermark or metadata.
const lastFormatKey="studio-last-formats"
function previousFormats():string[] {
  try {
    const ids=JSON.parse(readPreference(lastFormatKey) || "[]")
    return Array.isArray(ids) && ids.every(id=>typeof id==="string") ? [...new Set<string>(ids)] : []
  } catch { return [] }
}

export type StudioExport = {
  frames: Pick<Frame,"id"|"filename"|"rating">[]
  skipped: number
  destination: string
  review: {scope:string; anchor?:string; folder:string; stamp:string}
  options: {template:string; start:number; preset:string; edge?:number}
}

export function ExportDialog({
  studio,
  open,
  shootId,
  frameIds,
  frames,
  onLightroom,
  onOpenChange,
  onExported,
  onError,
}: {
  open: boolean
  shootId: string
  frameIds: string[]
  frames: StudioExport["frames"]
  studio?:StudioExport
  onLightroom: () => void
  onOpenChange: (open: boolean) => void
  onExported: (file: string, skipped: number) => void
  onError: (message: string) => void
}) {
  const [lastFormats,rememberFormats]=useState(previousFormats)
  const receiptEscape = useRef<(()=>void)|null>(null)
  const [builtin, setBuiltin] = useState<ExportPreset[]>([])
  const [custom, setCustom] = useState<ExportPreset[]>([])
  const [selected, setSelected] = useState<string[]>([studio?.options.preset ?? "print"])
  const [framing, setFraming] = useState<Framing>("smart")
  const [overrides, setOverrides] = useState<Record<string, Framing>>({})
  const [gallery, setGallery] = useState(false)
  const [template, setTemplate] = useState(studio?.options.template ?? "{original}")
  const [resizeMode, setResizeMode] = useState(studio?.options.edge ? "long_edge":"none")
  const [resizeValue, setResizeValue] = useState(String(studio?.options.edge ?? 2048))
  const [allowUpscale, setAllowUpscale] = useState(false)
  const [sharpen, setSharpen] = useState<(typeof SHARPEN)[number]>("Preset")
  const [text, setText] = useState("")
  const [placement, setPlacement] = useState<(typeof PLACEMENTS)[number]>("Bottom Right")
  const [opacity, setOpacity] = useState(28)
  const [scale, setScale] = useState(12)
  const [margin, setMargin] = useState(3)
  const [busy, setBusy] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const [job, setJob] = useState<DeliveryJob | null>(null)
  const [sharing, setSharing] = useState(false)
  const rememberShare = usePickerFocus(sharing)
  const [adding, setAdding] = useState(false)
  const [copied, setCopied] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [shoot, setShoot] = useState<{name: string; shot_at?: string | null}>()
  const [storage, setStorage] = useState<StorageInfo>()
  const [reconnecting, setReconnecting] = useState(false)
  const storageKey = useMemo(() => "delivery:" + shootId + ":" + [...frameIds].sort().join(","), [shootId, frameIds])
  const [disconnected, setDisconnected] = useState(() => {
    try { return sessionStorage.getItem(storageKey) }
    catch { return null }
  })
  const [customName, setCustomName] = useState("")
  const [pairSidecar, setPairSidecar] = useState<boolean>()
  const [savingPreset, setSavingPreset] = useState(false)
  const [presetMessage, setPresetMessage] = useState("")
  const frameKey = useMemo(() => frameIds.join(","), [frameIds])
  const photos = useMemo(() => {
    const ids = new Set(frameIds)
    return frames.filter(frame => ids.has(frame.id))
  }, [frames, frameIds])
  const sample = {
    original: photos[0]?.filename ?? "",
    shoot: shoot?.name || "Shoot",
    date: shoot?.shot_at?.slice(0, 10).replace(/-/g, "") || "undated",
    rating: photos[0]?.rating ?? 0,
  }
  const [previous, setPrevious] = useState<PreviousDelivery | null>(null)
  const [dismissed, setDismissed] = useState<string | null>(null)
  const lookup = open && !disconnected && !busy && !job ? storageKey : null
  const [checked, setChecked] = useState<string | null>(null)
  const checking = !!lookup && lookup !== checked
  const [stopping, setStopping] = useState(false)
  const invalidSize = resizeMode !== "none" && (!Number.isFinite(Number(resizeValue)) ||
    Number(resizeValue) <= 0 || (resizeMode !== "percent" && !Number.isInteger(Number(resizeValue))))

  useEffect(() => {
    if (!lookup) return
    let active = true
    const ids = new Set(frameKey.split(","))
    void api<PreviousDelivery>(`/shoots/${shootId}/export/unfinished`, {signal: AbortSignal.timeout(8000)})
      .then(last => {
        if (active && last.job_id !== dismissed && last.remaining && last.frame_ids.length === ids.size && last.frame_ids.every(id => ids.has(id))) {
          setPrevious(last)
        } else if (active) setPrevious(null)
      }).catch(() => {
        if (active) setPrevious(null)
        if (active) setLoadError("Couldn’t check for unfinished exports. Check the destination before starting another copy.")
      }).finally(() => { if (active) setChecked(lookup) })
    return () => { active = false }
  }, [lookup, shootId, frameKey, dismissed])

  useEffect(() => {
    if (!open) return
    const request = new AbortController()
    const signal = request.signal
    void Promise.all([
      api<{ builtin: ExportPreset[]; custom: ExportPreset[]; storage?: StorageInfo }>("/export/delivery/presets", {signal}),
      api<{name: string; shot_at?: string | null}>(`/shoots/${shootId}`, {signal}),
    ]).then(([payload, metadata]) => {
      if (signal.aborted) return
      setBuiltin(payload.builtin || [])
      setCustom(payload.custom || [])
      setStorage(payload.storage)
      setShoot(metadata)
    }).catch((err: Error) => {
      if (!signal.aborted) setLoadError(err.message || "Export settings did not load.")
    })
    return () => request.abort()
  }, [open, shootId])

  const chosen = selected.flatMap(id => [...builtin, ...custom].filter(item => item.id === id))
  const repeat=lastFormats.map(id=>[...builtin,...custom].find(item=>item.id===id))
  const source = chosen.length === 1 ? chosen[0] : null
  const [includeSource, setIncludeSource] = useState(!studio)
  const [credit, setCredit] = useState<Record<string, string>>({})
  // Never render the previous client's fields for a new shoot or selection.
  const deliveryKey = open ? storageKey : null
  const [creditKey, setCreditKey] = useState(deliveryKey)
  if (creditKey !== deliveryKey) {
    setCreditKey(deliveryKey)
    setIncludeSource(true)
    setCredit({})
  }
  const iptc = Object.fromEntries(Object.entries(credit).filter(([, value]) => value.trim()))
  const fieldCount = Object.keys(iptc).length
  const hasImage = chosen.some(p => p.format !== "xmp")
  const sidecars = chosen.some(p => p.format === "xmp" || p.xmp)
  const metadataIssue = sidecars && !includeSource
    ? "Remove XMP sidecars or include source details. Sidecars can contain private tags."
    : fieldCount && !hasImage
    ? "Choose a JPEG or TIFF preset or clear the IPTC fields."
    : iptc.keywords && !iptc.keywords.split(",").some(word => word.trim())
    ? "Enter a keyword or clear the field." : ""
  const social = chosen.some(item => item.aspect === "4:5")
  const canGallery = chosen.length === 1 && chosen[0].format === "jpeg" && !chosen[0].xmp
  const includeGallery = canGallery && gallery
  const numberedDraft=studio?.options.template.match(/^([^{}]+?)([-_ ])(\{seq:0\d+d\})$/)
  const [simpleName,setSimpleName]=useState(!!numberedDraft)
  const [prefix,setPrefix]=useState(numberedDraft?.[1] ?? "")
  const sequence=numberedDraft?.[3] ?? "{seq:04d}"
  const separator=numberedDraft?.[2] ?? "-"
  const [start,setStart]=useState(String(studio?.options.start ?? 1))
  const [limit,setLimit]=useState("")
  const numbered=/\{seq(?::0?\d+d|[34])?\}/.test(template)
  const startAt=numbered ? Number(start) : 1
  const badStart=!Number.isInteger(startAt)||startAt<1||startAt>999999999
  const capped=chosen.some(p=>p.format==="jpeg") && limit!==""
  const badLimit=capped && !(Number(limit)>=0.1 && Number(limit)<=100)
  const invalidWidth = Array.from(template.matchAll(/\{seq:(\d+)d\}/g)).some(m => Number(m[1]) > 12)
  const [quickSize,setQuickSize] = useState(false)
  const compact = quickSize && source?.id==="web" && resizeMode==="long_edge" && resizeValue==="1600" && !allowUpscale
  function activeSize(item:ExportPreset) {
    if (!studio || item.format==="xmp" || !selected.includes(item.id) || resizeMode==="none") return undefined
    if (invalidSize) return "Check size"
    if (resizeMode==="percent") return resizeValue+"%"
    return resizeValue+" px "+(resizeMode==="long_edge"?"long":"short")+" edge"
  }
  function displayName(item:ExportPreset) {
    if (compact && item.id==="web") return "Compact JPEG"
    if (activeSize(item) && (item.id==="print" || item.id==="archive")) return item.format==="tiff" ? "Sized TIFF" : "Sized JPEG"
    return item.name
  }
  const canCompact = (source?.id==="print" || source?.id==="web") && resizeMode==="none" && builtin.some(p=>p.id==="web")
  function compactDelivery(enabled:boolean) {
    setQuickSize(enabled)
    setSelected([enabled ? "web" : "print"])
    setResizeMode(enabled ? "long_edge" : "none")
    setResizeValue(enabled ? "1600" : "2048")
    setAllowUpscale(false)
    setPairSidecar(undefined)
    setPresetMessage("")
  }
  function exampleName(item:ExportPreset, index:number) {
    const preset = item.id
    const ext = item.format === "tiff" ? ".tif" : item.format === "xmp" ? ".xmp" : ".jpg"
    const folder = chosen.length > 1 ? safeToken(preset) + "/" : ""
    const suffix = !studio && !includeGallery && chosen.length === 1 && !template.includes("{preset}") ? "_" + safeToken(preset) : ""
    const photo = photos[index]
    const name = previewFilename(template, {...sample, original:photo?.filename ?? "", rating:photo?.rating ?? 0, seq:index+(badStart?1:startAt), preset}) + suffix
    return folder + name + ext + (item.xmp && ext !== ".xmp" ? " + XMP" : "")
  }
  const examples = chosen.map(item=>exampleName(item,0))
  const fileCount = photos.length * chosen.reduce((n, item) => n + (item.xmp && item.format !== "xmp" ? 2 : 1), 0)

  function pickFormats(ids:string[]) {
    setQuickSize(false)
    setResizeMode("none")
    setAllowUpscale(false)
    setPairSidecar(undefined)
    setPresetMessage("")
    setSelected(ids)
  }

  function togglePreset(id: string) {
    setQuickSize(false)
    if (compact) {
      setResizeMode("none")
      setResizeValue("2048")
    }
    setPairSidecar(undefined)
    setPresetMessage("")
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]))
  }

  async function saveCustom() {
    if (!customName.trim() || !source || savingPreset || invalidSize) return
    setSavingPreset(true)
    setPresetMessage("")
    const inherit = resizeMode === "none"
    const mode = inherit ? source.resize_mode : resizeMode
    const size = (key: "long_edge" | "short_edge" | "percent") =>
      mode === key ? (inherit ? source[key] : Number(resizeValue)) : null
    try {
      const saved = await api<ExportPreset>("/export/delivery/presets", {
        method: "POST",
        body: JSON.stringify({
          name: customName.trim(),
          format: source.format,
          icc: source.icc,
          quality: source.quality,
          aspect: source.aspect,
          xmp: pairSidecar ?? source.xmp,
          resize_mode: mode,
          long_edge: size("long_edge"),
          short_edge: size("short_edge"),
          percent: size("percent"),
          allow_upscale: inherit ? source.allow_upscale : allowUpscale,
          sharpen: sharpen === "Preset" ? source.sharpen : sharpen.toLowerCase(),
        }),
      })
      setCustom((rows) => [...rows.filter((row) => row.id !== saved.id), saved])
      setQuickSize(false)
      setSelected([saved.id])
      setPairSidecar(undefined)
      setCustomName("")
      setPresetMessage(`Saved and selected ${saved.name}.`)
    } catch (err) {
      setPresetMessage(err instanceof Error ? err.message : "Could not save that preset.")
    } finally {
      setSavingPreset(false)
    }
  }

  async function removeCustom(id: string) {
    try {
      await api(`/export/delivery/presets/${id}`, { method: "DELETE" })
      setCustom((rows) => rows.filter((row) => row.id !== id))
      setSelected((rows) => rows.filter((item) => item !== id))
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not delete that preset.")
    }
  }

  async function poll(id: string) {
    let failures = 0
    while (true) {
      try {
        const next = await api<DeliveryJob>(`/export/delivery/jobs/${id}`, {signal: AbortSignal.timeout(15000)})
        if (!next?.status) throw new Error("Missing export status")
        failures = 0
        setReconnecting(false)
        setJob(next)
        if (["done", "cancelled", "error"].includes(next.status)) return next
        await new Promise(resolve => setTimeout(resolve, 300))
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) throw err
        if (++failures > 3) throw err
        setReconnecting(true)
        await new Promise(resolve => setTimeout(resolve, 500 * 2 ** (failures - 1)))
      }
    }
  }

  function remember(id: string | null) {
    try {
      if (id) sessionStorage.setItem(storageKey, id)
      else sessionStorage.removeItem(storageKey)
    } catch { /* Private browsing may disable storage. Polling still works. */ }
  }

  async function track(id: string, formats?:string[]) {
    remember(id)
    setJobId(id)
    setPrevious(null)
    setChecked(null)
    setDisconnected(null)
    setBusy(true)
    setLoadError(null)
    try {
      const done = await poll(id)
      remember(null)
      if (done.result?.low_space || done.result?.interrupted && done.result.remaining?.length) return
      if (done.status === "cancelled") {
        setLoadError(`Cancelled. ${done.file_count} ${done.file_count === 1 ? "file" : "files"} written before stopping.`)
        return
      }
      if (done.status === "error" || !done.file_count) {
        const message = done.status === "error" ? done.message || "Export failed." : "No files written. Check the skipped photos below."
        setLoadError(message)
        onError(message)
        return
      }
      if (formats && done.status==="done" && !done.result?.skipped?.length && !done.result?.remaining?.length &&
          !done.result?.gallery_error && !done.result?.interrupted && done.completed===done.total) {
        storePreference(lastFormatKey,JSON.stringify(formats))
        rememberFormats(formats)
      }
      const file = done.file_count === 1 ? done.result?.files?.[0] : done.output_folder
      onExported(file || done.output_folder, done.result?.skipped?.length ?? 0)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        remember(null)
        setJob(null)
        setLoadError("This export is no longer available. Check the output folder before exporting again.")
      } else {
        setDisconnected(id)
      }
    } finally {
      setReconnecting(false)
      setBusy(false)
    }
  }

  async function confirm(resume?: string) {
    if (!frameIds.length) {
      onError("Choose a photo to export.")
      return
    }
    if (!resume && metadataIssue) return
    if (!resume && !selected.length) {
      onError("Choose at least one export preset.")
      return
    }
    setBusy(true)
    setJobId(null)
    setJob(null)
    setPrevious(null)
    setChecked(null)
    setLoadError(null)
    setStopping(false)
    try {
      const watermark = text.trim()
        ? { text: text.trim(), placement, opacity, scale, margin }
        : undefined
      const resize =
        resizeMode === "none"
          ? undefined
          : {
              mode: resizeMode,
              long_edge: resizeMode === "long_edge" ? Number(resizeValue) || undefined : undefined,
              short_edge: resizeMode === "short_edge" ? Number(resizeValue) || undefined : undefined,
              percent: resizeMode === "percent" ? Number(resizeValue) || undefined : undefined,
              allow_upscale: allowUpscale,
            }
      const started = await api<{ job_id: string }>(`/shoots/${shootId}/export/delivery`, {
        method: "POST",
        body: JSON.stringify(resume ? { resume_job: resume } : {
          frame_ids: frameIds,
          ...(studio ? {studio_delivery:studio.review} : {}),
          preset_ids: selected,
          gallery: includeGallery,
          ...(!includeSource ? {include_source_metadata: false} : {}),
          ...(fieldCount ? {iptc} : {}),
          ...(social ? { framing, framing_overrides: overrides } : {}),
          template,
          ...(numbered && startAt!==1 ? {sequence_start:startAt} : {}),
          ...(capped ? {jpeg_max_bytes:Math.round(Number(limit)*1e6)} : {}),
          output_mode: selected.length > 1 ? "subfolder" : "suffix",
          resize,
          sharpen: sharpen === "Preset" ? undefined : sharpen.toLowerCase(),
          watermark,
        }),
      })
      await track(started.job_id,resume ? undefined : selected)
    } catch (err) {
      const message = err instanceof Error ? err.message : "Export failed."
      setLoadError(message)
      onError(message)
    } finally {
      setBusy(false)
    }
  }

  async function stopJob() {
    if (!jobId) return
    try {
      setStopping(true)
      await api(`/export/delivery/jobs/${jobId}/cancel`, { method: "POST" })
    } catch (err) {
      setStopping(false)
      onError(err instanceof Error ? err.message : "Could not cancel export.")
    }
  }

  const recovered = !checking && !busy && !disconnected && !job && previous?.interrupted ? previous : null
  const remaining = job?.result?.remaining?.length ?? 0
  const paused = !busy && job?.result?.low_space
  const finished = !busy && !remaining && job?.status === "done" && job.file_count > 0 && !job.result?.skipped?.length
  const shareCount = finished && job.finder && isTauri() && !paused && !job.result?.cancelled
    && job.result?.identities?.length === job.file_count
    ? job.result.files?.filter(file => /\.(jpe?g|tiff?)$/i.test(file)).length ?? 0 : 0
  const photoCount = shareCount ? job?.result?.files?.filter(file=>/\.jpe?g$/i.test(file)).length ?? 0 : 0
  const progressPct = job?.total ? Math.round((job.completed / job.total) * 100) : Math.round((job?.progress || 0) * 100)

  return (
    <Modal
      open={open}
      onOpenChange={value => { if (!busy && !sharing && !adding) onOpenChange(value) }}
      title={recovered || job?.result?.interrupted && remaining ? "Interrupted export" : disconnected ? "Check export status" : paused ? "Export paused" : finished ? job.result?.gallery_error ? "JPEGs saved" : "Export complete" : busy ? "Exporting photos" : "Export"}
      xl={!finished && !recovered}
      wide={finished}
      focusTitle
      testId="export-dialog"
      onEscapeKeyDown={event=>{if(receiptEscape.current){event.preventDefault();receiptEscape.current()}}}
      footer={
        <div className={`flex flex-wrap items-center justify-between gap-2 ${finished ? "delivery-receipt-actions" : ""}`}>
          <div className="min-w-0 flex-1" data-testid="export-progress">
            {finished && <Button variant="ghost" size="sm" disabled={sharing || adding} onClick={() => { setCredit({}); setIncludeSource(true); setJob(null); setCopied(false); setLoadError(null) }}>New export</Button>}
            {!busy && !job && !recovered && !disconnected && <div className="export-summary" role="status">
              {fileCount>0 ? <><strong>{fileCount} {fileCount===1?"file":"files"}{includeGallery?" + gallery":""}</strong>
                <span>{chosen.map(preset=>[displayName(preset),activeSize(preset)].filter(Boolean).join(" · ")).join(" · ")}</span></> : "Choose an export preset"}
            </div>}
            {!finished && (busy || job) && (
              <div>
                <div className="mb-1 flex items-center justify-between gap-2 text-[11px] text-[var(--muted)]">
                  <span className="truncate">
                    {job?.completed ?? 0} / {job?.total ?? frameIds.length * Math.max(1, selected.length)}
                    {job?.current_filename ? ` · ${job.current_filename}` : ""}
                    {job?.preset_name ? ` · ${job.preset_name}` : ""}
                  </span>
                  <span className="num shrink-0">{progressPct}%</span>
                </div>
                <div className="h-1 overflow-hidden rounded-full bg-[var(--hover)]" role="progressbar" aria-label="Export progress" aria-valuenow={progressPct} aria-valuemin={0} aria-valuemax={100}>
                  <div className="h-full rounded-full bg-[var(--accent-tint)]" style={{ width: `${progressPct}%` }} />
                </div>
              </div>
            )}
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            {busy ? (
              <Button data-testid="export-cancel-job" disabled={!jobId || stopping} onClick={() => void stopJob()}>
                {stopping ? "Stopping…" : "Cancel"}
              </Button>
            ) : (
              <Button disabled={sharing || adding} onClick={() => onOpenChange(false)}>{job || recovered ? "Close" : "Cancel"}</Button>
            )}
            {disconnected ? <Button variant="primary" onClick={() => void track(disconnected)}>Check status</Button>
            : recovered ? <Button variant="primary" data-testid="export-restore" onClick={() => void confirm(recovered.job_id)}>
              Resume export
            </Button>
            : !busy && job && remaining > 0 ? (
              <Button variant="primary" data-testid="export-resume" onClick={() => void confirm(job.job_id)}>
                {paused || job.status === "cancelled" ? "Resume" : "Retry"} {remaining}
              </Button>
            ) : finished ? <>
              <Button variant={job.finder ? "outline" : "primary"} onClick={() => {
              void navigator.clipboard.writeText(job.output_folder).then(()=>setCopied(true)).catch(()=>setLoadError("Select the folder path to copy it."))
              }}><Copy size={14} aria-hidden />{copied ? "Copied" : "Copy folder path"}</Button>
              {shareCount > 0 && <Button disabled={sharing || adding} data-testid="export-share"
                title="Open the macOS share menu for JPEG and TIFF files only"
                onClick={event => {
                  rememberShare(event.currentTarget)
                  setSharing(true)
                  setLoadError(null)
                  void invoke("share_delivery", { job: job.job_id, count: shareCount })
                    .catch(() => setLoadError("Couldn’t open Share. Check the exported files in Finder and try again."))
                    .finally(() => setSharing(false))
                }}><Share size={15} aria-hidden />{sharing ? "Opening…" : "Share " + shareCount + "…"}</Button>}
              {job.finder && <Button variant="primary" data-testid="export-reveal" onClick={() => {
                setLoadError(null)
                void api(`/export/delivery/jobs/${job.job_id}/reveal`, { method: "POST" })
                  .catch(() => setLoadError("Finder couldn't open this folder. Check the folder location below."))
              }}><FolderOpen size={16} aria-hidden />Open in Finder</Button>}
            </> : <Button variant="primary" data-testid="export-confirm" disabled={busy || savingPreset || checking || !!metadataIssue || badLimit || badStart || invalidWidth || photos.length !== frameIds.length || !selected.length || chosen.length !== selected.length || invalidSize || !frameIds.length} onClick={() => void confirm()}>
              {busy ? "Exporting…" : chosen.length > 1 ? `Export ${fileCount} files` : `Export ${frameIds.length}`}
            </Button>}
          </div>
        </div>
      }
    >
      {!disconnected && !busy && !job && !checking && previous && !recovered && <div className="mb-4 flex items-center justify-between gap-3 rounded-lg bg-[var(--hover)] p-3 text-xs">
        <span>{previous.remaining} unfinished from your last export</span>
        <Button size="sm" data-testid="export-restore" onClick={() => void confirm(previous.job_id)}>Resume previous export</Button>
      </div>}
      {photoCount>0 && job && <AddToPhotos key={"photos-"+job.job_id} job={job.job_id} count={photoCount}
        busy={sharing || adding} onBusy={value=>{setAdding(value);if(value) setLoadError(null)}}/>}
      {loadError && <p role="alert" className="text-[var(--bad)]">{loadError}</p>}
      {!!job?.result?.skipped?.length && <details open className="mb-3 text-[var(--warn)]">
        <summary>{job.result.skipped.length} skipped</summary>
        <ul className="max-h-28 overflow-y-auto">{job.result.skipped.map((skip, index) =>
          <li key={index}>{skip.filename || skip.frame_id} · {skip.preset} · {skip.error}</li>)}</ul>
      </details>}
      {recovered ? <section className="delivery-recovery" data-testid="delivery-recovery">
        <div className="delivery-strip">{frameIds.slice(0, 5).map(id =>
          <PhotoThumb key={id} src={previewUrl(id)} className="h-full min-w-0 flex-1" />
        )}</div>
        <h3>{recovered.saved} {recovered.saved === 1 ? "file" : "files"} saved · {recovered.remaining} remaining</h3>
        <p>{recovered.presets?.join(" · ")}</p>
        <p>Resume with the original settings and numbering. Saved files stay in place.</p>
        <details><summary>Destination folder</summary><p className="select-all break-all">{recovered.output_folder}</p></details>
        <Button size="sm" variant="ghost" onClick={() => setPrevious(null)}>Start a new export</Button>
      </section> : disconnected ? <p role="alert" className="py-4">Your export may still be running. Check its progress without starting another copy.</p>
        : !busy && job && remaining > 0 ? <div className="py-4 text-sm text-[var(--muted)]">
        {job.result?.interrupted && <p className="mb-3">{job.file_count} saved · {remaining} remaining after restart</p>}
        {paused && <div role="alert" className="mb-3 text-[var(--warn)]">
          <strong>Free up space on the export drive.</strong>
          <p>{job.file_count} {job.file_count === 1 ? "file" : "files"} saved · {remaining} remaining. Keep at least 1 GiB free in addition to room for the next file.</p>
        </div>}
        <p>Continue with the same settings and numbering. Completed files stay in place.</p>
        <p className="mt-2 select-all break-all text-xs">{job.output_folder}</p>
        <Button className="mt-4" size="sm" onClick={() => { setDismissed(job.job_id); setJob(null); setLoadError(null) }}>Start a new export</Button>
      </div> : finished ? <DeliveryReceipt escapeRef={receiptEscape} key={job.job_id} job={job} frames={frameIds} shoot={sample.shoot} /> : busy ? (
        <div className="delivery-running" role="status">
          <div className="delivery-strip">{frameIds.slice(0, 5).map(id =>
            <PhotoThumb key={id} src={previewUrl(id)} className="h-full min-w-0 flex-1" />
          )}</div>
          <h3>{sample.shoot}</h3>
          <p>{reconnecting ? "Reconnecting to your export…" : stopping ? "Finishing the current file…" : "Keep this window open. Completed files stay in place if you cancel."}</p>
        </div>
      ) : <fieldset>
      <div className="delivery-selection">
        <div className="delivery-samples">{photos.slice(0, 4).map(photo =>
          <PhotoThumb key={photo.id} src={previewUrl(photo.id)} className="size-full" />
        )}</div>
        <div className="min-w-0">
          <strong className="block truncate">{photos.length === 1 ? sample.original : sample.shoot}</strong>
          <div aria-live="polite" data-testid="delivery-count">{photos.length} {photos.length === 1 ? "photo" : "photos"} · {fileCount} {fileCount === 1 ? "file" : "files"}{includeGallery ? " + gallery" : ""}</div>
        </div>
      </div>
      {studio && <div className="my-3 grid gap-1 text-xs" data-testid="studio-delivery">
        <strong>{({frame:"This photo",stars:"Five stars",scene:"This scene",story:"Story",shoot:"Whole shoot",shortlist:"Flagged photos",group:"Reviewed group"} as Record<string,string>)[studio.review.scope]} · Edited copies only</strong>
        {studio.skipped>0 && <span>{studio.skipped} unedited or rejected skipped</span>}
        <details>
          <summary className="cursor-pointer py-1">Save in {studio.review.folder}{resizeMode === "long_edge" && !invalidSize ? " · "+resizeValue+" px long edge" : ""}</summary>
          <span className="select-all break-all text-[var(--muted)]">{studio.destination}</span>
        </details>
      </div>}
      {storage?.free_bytes != null && storage.free_bytes < 8 * 1024 ** 3 &&
        <p className="mt-3 text-xs text-[var(--warn)]" role="status" data-testid="delivery-storage">
          {(storage.free_bytes / 1024 ** 3).toFixed(1)} GiB available on the export drive. Export pauses to keep {storage.reserve_bytes / 1024 ** 3} GiB free.
        </p>}
      {photos.length !== frameIds.length && <p role="alert">Some photos are unavailable. Reopen the shoot and check your selection.</p>}
      <div className="delivery-routes" role="group" aria-label="Quick delivery">
        {[["web","Client JPEGs","2,048 px"],["print","Print","Full resolution"]].map(([id,label,size])=>
          <button key={id} type="button" disabled={savingPreset || !builtin.some(item=>item.id===id)}
            aria-pressed={source?.id===id && resizeMode==="none"} onClick={()=>pickFormats([id])}>
            <strong>{label}</strong><span>{size}</span>
          </button>)}
        <button type="button" disabled={savingPreset || !frameIds.length} onClick={()=>{
          onOpenChange(false)
          onLightroom()
        }}>
          <strong>Finish in Lightroom</strong><span>Review XMPs…</span>
        </button>
        {repeat.length>0 && repeat.every(Boolean) && <button type="button" disabled={savingPreset} data-testid="repeat-formats"
          title={repeat.map(item=>item?.name).join(" + ")} onClick={()=>pickFormats(lastFormats)}>
          <strong>Last presets</strong><span>{repeat.map(item=>item?.name).join(" + ")}</span>
        </button>}
      </div>
      <div className="delivery-layout mt-4 grid gap-6 md:grid-cols-2">
        <section>
          <div className="flex flex-wrap items-center justify-between gap-1">
            <h3 className="text-[12px] font-medium text-[var(--ink)]">Presets</h3>
            {(canCompact || compact) && <button type="button" disabled={savingPreset} className="text-xs text-[var(--accent-tint)] py-1"
              data-testid="compact-delivery" onClick={()=>compactDelivery(!compact)}>
              {compact ? "Switch to full resolution" : "Smaller JPEGs · 1600 px"}
            </button>}
          </div>
          <div className="delivery-formats mt-1.5 grid gap-1.5">
            {builtin.map((item) => (
              <label
                key={item.id}
                data-testid={PRESET_TEST[item.id] || `export-preset-${item.id}`}
                className={`flex cursor-pointer items-start gap-2 rounded-md border px-2.5 py-1.5 text-left text-[12px] ${selected.includes(item.id) ? "border-[var(--accent)] bg-white/5" : "border-[var(--line)]"}`}
              >
                <input
                  type="checkbox"
                  className="mt-0.5"
                  disabled={savingPreset}
                  checked={selected.includes(item.id)}
                  onChange={() => togglePreset(item.id)}
                />
                <span>
                  <span className="font-medium text-[var(--ink)]">{displayName(item)}</span>
                  <span className="mt-0.5 block text-[11px] text-[var(--faint)]">{compact && item.id==="web" ? "JPEG 85 · sRGB · 1600 px max · No upscaling" : describePreset(item,activeSize(item))}</span>
                </span>
              </label>
            ))}
            {custom.map((item) => (
              <div
                key={item.id}
                data-testid={`export-preset-${item.id}`}
                className={`flex items-start gap-2 rounded-md border px-2.5 py-1.5 text-[12px] ${selected.includes(item.id) ? "border-[var(--accent)] bg-white/5" : "border-[var(--line)]"}`}
              >
                <input type="checkbox" aria-label={item.name} disabled={savingPreset} className="mt-0.5" checked={selected.includes(item.id)} onChange={() => togglePreset(item.id)} />
                <span className="min-w-0 flex-1">
                  <span className="font-medium text-[var(--ink)]">{item.name}</span>
                  <span className="mt-0.5 block text-[11px] text-[var(--faint)]">Custom · {describePreset(item,activeSize(item))}</span>
                </span>
                <button type="button" className="text-[11px] text-[var(--faint)]" aria-label={`Delete ${item.name}`} disabled={savingPreset} data-testid={`export-preset-delete-${item.id}`} onClick={() => void removeCustom(item.id)}>
                  Delete
                </button>
              </div>
            ))}
          </div>
          {chosen.some(item => item.icc === "display-p3") && (
            <p role="note" className="mt-2 text-xs text-[var(--muted)]">
              Display P3 can retain richer colors than the sRGB preview. Confirm your lab accepts P3 and proof the TIFF before printing.
            </p>
          )}
          <details className="studio-disclosure mt-3"><summary>Save as a preset</summary>
            {!source || source.format === "xmp" ? <p className="mt-2 text-xs text-[var(--muted)]">Select one JPEG or TIFF preset to customize.</p> :
              <div className="mt-2 grid gap-3 text-xs">
                <p className="text-[var(--muted)]">Save {source.name} with your size and sharpening. Naming, gallery and watermark stay with this export.</p>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={pairSidecar ?? source.xmp} disabled={savingPreset}
                    onChange={e=>{setPairSidecar(e.target.checked);setPresetMessage("")}}/>
                  Include a matching XMP for each photo
                </label>
                <div className="flex gap-2">
                  <Input aria-label="Preset name" data-testid="export-custom-name" className="h-8 min-w-0" value={customName} disabled={savingPreset}
                    placeholder="Preset name" onChange={event=>{setCustomName(event.target.value);setPresetMessage("")}}/>
                  <Button size="sm" data-testid="export-custom-save" disabled={savingPreset || !customName.trim() || invalidSize} onClick={()=>void saveCustom()}>
                    {savingPreset?"Saving…":"Save"}
                  </Button>
                </div>
                {presetMessage && <p role="status" className="break-words text-[var(--muted)]">{presetMessage}</p>}
              </div>}
          </details>
        </section>
        {social && frameIds.length > 0 && <SocialFraming ids={frameIds} mode={framing} overrides={overrides}
          onMode={setFraming} onOverrides={setOverrides} />}
        <section className="grid min-w-0 content-start gap-3">
          <h3 className="text-[var(--ink)]">Options</h3>
          <label className="delivery-gallery">
            <input data-testid="export-gallery" type="checkbox" disabled={!canGallery} checked={includeGallery}
              onChange={e => setGallery(e.target.checked)} />
            <span><strong>Offline gallery</strong>
              <span>{canGallery ? "Let clients choose favorites offline. No upload." : "Choose one JPEG preset without sidecars to include a gallery."}</span>
            </span>
          </label>
          <div className="delivery-naming">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="delivery-name">{photos.length>1 ? "Batch rename" : "File name"}</label>
              <select aria-label="Naming pattern" value="" onChange={e => {
                const custom=e.target.value==="custom-numbered"
                setSimpleName(custom)
                setTemplate(custom ? (prefix.trim() ? prefix.trim()+separator : "")+sequence : e.target.value)
              }}>
                <option value="" disabled>Patterns</option>
                <option value="{original}">Original name</option>
                <option value="custom-numbered">Custom name + number</option>
                <option value="{shoot}_{seq:04d}">Shoot + number</option>
                <option value="{date}_{seq:04d}">Date + number</option>
                <option value="{seq:04d}">Number only</option>
                <option value="{date}_{original}">Date + original</option>
                <option value="{original}_{rating}">Original + rating</option>
                <option value="{shoot}_{seq:04d}_{preset}">Shoot + number + preset</option>
              </select>
            </div>
            {simpleName ? <Input id="delivery-name" placeholder="Name before the number" className="mt-1 h-8" maxLength={140}
              value={prefix} onChange={e=>{
                const name=e.target.value.replace(/[{}]/g,"")
                setPrefix(name)
                setTemplate((name.trim()?name.trim()+separator:"")+sequence)
              }}/> : <Input id="delivery-name" aria-invalid={invalidWidth} maxLength={180} data-testid="export-template" className="mt-1 h-8" value={template} onChange={event => setTemplate(event.target.value)} />}
            {numbered && <label className="mt-2 flex items-center justify-between gap-2">Start number
              <Input className="h-8 w-28" type="number" min={1} max={999999999} aria-invalid={badStart} value={start} onChange={e=>setStart(e.target.value)}/>
            </label>}
            {badStart && <p role="alert">Choose a whole number from 1 to 999999999.</p>}
            {invalidWidth ? <p role="alert">Use up to 12 digits for the sequence number.</p> :
              <div data-testid="export-filename-preview">
                {!shoot ? "Loading…" : !examples.length ? "Choose a preset" : examples.map((example, i) =>
                  <div key={chosen[i].id} title={example}>{example}</div>)}
                {shoot && photos.length>1 && chosen.length>0 && <details className="mt-1 text-[var(--muted)]">
                  <summary className="cursor-pointer py-1">Preview names · {photos.length} photos</summary>
                  <p className="mb-1">Export copies only. Existing names may get a numbered suffix.</p>
                  {(photos.length>4 && !studio ? [0,1,photos.length-1] : photos.map((_,i)=>i)).map(index=>
                    <div key={index} className="py-1">
                      {!studio && index>1 && photos.length>4 && <div>…</div>}
                      {photos[index].filename}
                      {chosen.map(item=><div key={item.id} className="text-[var(--ink)]">→ {exampleName(item,index)}</div>)}
                    </div>)}
                </details>}
              </div>}
          </div>
          {chosen.some(p=>p.format==="jpeg") && <div className="text-xs">
            <label className="flex items-center justify-between gap-2">Max MB per JPEG
              <Input type="number" className="h-8 w-28" min={0.1} max={100} step="any" placeholder="No limit" aria-invalid={badLimit}
                value={limit} onChange={e=>setLimit(e.target.value)}/>
            </label>
            {badLimit ? <p role="alert">Choose 0.1 to 100 MB.</p> : capped && <p className="mt-1 text-[var(--muted)]">Keeps dimensions. Skips files that cannot fit at quality 70 or higher.</p>}
          </div>}
          <details className="studio-disclosure"><summary>Size & sharpening{resizeMode !== "none" || sharpen !== "Preset" ? " · Custom" : ""}</summary>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-[12px] text-[var(--faint)]">
              Resize
              <select
                data-testid="export-resize-mode"
                className="mt-1 h-8 w-full rounded-md border border-[var(--line)] bg-black/30 px-2 text-[12px] text-[var(--ink)]"
                value={resizeMode}
                onChange={(event) => {
                  const mode = event.target.value
                  if (mode === "percent") setResizeValue("100")
                  else if (resizeMode === "percent") setResizeValue("2048")
                  setQuickSize(false)
                  setResizeMode(mode)
                }}
              >
                {RESIZE_MODES.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-[12px] text-[var(--faint)]">
              {resizeMode === "percent" ? "Size (%)" : "Size (px)"}
              <Input aria-invalid={invalidSize} inputMode="decimal" data-testid="export-resize-value" className="mt-1 h-8" value={resizeValue} disabled={resizeMode === "none"} onChange={(event) => {setQuickSize(false);setResizeValue(event.target.value)}} />
            </label>
          </div>
          {invalidSize && <p role="alert" className="text-xs text-[var(--warn)]">{resizeMode === "percent" ? "Enter a positive percentage." : "Enter a whole number of pixels above zero."}</p>}
          <label className="flex items-center gap-2 text-[12px] text-[var(--muted)]">
            <input data-testid="export-allow-upscale" type="checkbox" checked={allowUpscale} onChange={(event) => {setQuickSize(false);setAllowUpscale(event.target.checked)}} />
            Allow upscale
          </label>
          <div>
            <p className="text-[12px] text-[var(--faint)]">Output sharpen</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {SHARPEN.map((item) => (
                <button
                  key={item}
                  type="button"
                  data-testid={`export-sharpen-${item.toLowerCase()}`}
                  className={`h-7 rounded-md border px-2 text-[11px] ${sharpen === item ? "border-[var(--accent)] text-[var(--ink)]" : "border-[var(--line)] text-[var(--muted)]"}`}
                  onClick={() => setSharpen(item)}
                >
                  {item}
                </button>
              ))}
            </div>
          </div>
          </details>
          {(hasImage || !includeSource || fieldCount > 0) && (
            <details className="studio-disclosure delivery-metadata" data-testid="delivery-metadata">
              <summary>Metadata <span>{includeSource ? "Camera & credit" : "No source details"}{fieldCount ? " · " + fieldCount + (fieldCount === 1 ? " field" : " fields") : ""}</span></summary>
              <label className="source-credit">
                <input type="checkbox" checked={includeSource} onChange={e => setIncludeSource(e.target.checked)} />
                Include camera, date and original credit
              </label>
              <p>JPEGs and TIFFs exclude GPS, ratings and private tags.</p>
              <div className="publication-title">
                <strong>IPTC for this delivery</strong>
                {fieldCount > 0 && <button type="button" onClick={() => setCredit({})}>Clear fields</button>}
              </div>
              <p>Applies to every image. Entered credits replace existing ones.</p>
              <div className="publication-fields">
                {publicationFields.map(([key, label, max]) => (
                  <label key={key}>{label}
                    {key === "caption" ?
                      <textarea rows={2} maxLength={max} autoComplete="off" value={credit[key] ?? ""}
                        onChange={e => setCredit({...credit, [key]: e.target.value})} /> :
                      <Input maxLength={max} autoComplete="off" value={credit[key] ?? ""}
                        placeholder={key === "keywords" ? "Separate with commas" : undefined}
                        onChange={e => setCredit({...credit, [key]: e.target.value})} />}
                  </label>
                ))}
              </div>
            </details>
          )}
          {metadataIssue ? <p role="alert" className="text-xs text-[var(--warn)]">{metadataIssue}</p> :
            sidecars && <p className="text-xs text-[var(--muted)]">Separate XMP files can contain ratings and private tags. Delivery credits only apply to JPEGs and TIFFs.</p>}
          <details className="studio-disclosure"><summary>Watermark{text.trim() ? " · On" : ""}</summary><div className="grid gap-3">
          <Input data-testid="watermark-text" className="h-8" value={text} placeholder="Optional text" onChange={(event) => setText(event.target.value)} />
          <select
            data-testid="watermark-anchor"
            className="h-8 w-full rounded-md border border-[var(--line)] bg-black/30 px-2 text-[12px] text-[var(--ink)]"
            value={placement}
            onChange={(event) => setPlacement(event.target.value as (typeof PLACEMENTS)[number])}
          >
            {PLACEMENTS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
          <label className="block text-[11px] text-[var(--muted)]">
            <span className="flex justify-between text-[var(--faint)]">
              Opacity <span className="num">{opacity}%</span>
            </span>
            <input data-testid="watermark-opacity" className="mt-1 w-full" type="range" min={5} max={80} value={opacity} onChange={(event) => setOpacity(Number(event.target.value))} />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-[11px] text-[var(--muted)]">
              <span className="flex justify-between text-[var(--faint)]">
                Scale <span className="num">{scale}%</span>
              </span>
              <input data-testid="watermark-scale" className="mt-1 w-full" type="range" min={4} max={40} value={scale} onChange={(event) => setScale(Number(event.target.value))} />
            </label>
            <label className="block text-[11px] text-[var(--muted)]">
              <span className="flex justify-between text-[var(--faint)]">
                Margin <span className="num">{margin}%</span>
              </span>
              <input data-testid="watermark-margin" className="mt-1 w-full" type="range" min={1} max={12} value={margin} onChange={(event) => setMargin(Number(event.target.value))} />
            </label>
          </div>
          </div></details>
        </section>
      </div>
      </fieldset>}
    </Modal>
  )
}

export function ExportPresetsSection() {
  const [builtin, setBuiltin] = useState<ExportPreset[] | null>(null)
  const [custom, setCustom] = useState<ExportPreset[]>([])
  const [name, setName] = useState("")
  const [format, setFormat] = useState("jpeg")
  const [quality, setQuality] = useState(90)
  const [profile, setProfile] = useState("srgb")
  const [longEdge, setLongEdge] = useState("")
  const [sharpen, setSharpen] = useState("off")
  const [xmp, setXmp] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  function load() {
    void api<{ builtin: ExportPreset[]; custom: ExportPreset[] }>("/export/delivery/presets")
      .then((payload) => {
        setBuiltin(payload.builtin || [])
        setCustom(payload.custom || [])
      })
      .catch((err: Error) => setError(err.message || "Export presets did not load."))
  }

  useEffect(load, [])

  async function save() {
    setError(null)
    setMessage(null)
    try {
      const saved = await api<ExportPreset>("/export/delivery/presets", {
        method: "POST",
        body: JSON.stringify({
          name,
          format,
          icc: format === "tiff" ? profile : undefined,
          quality,
          long_edge: longEdge ? Number(longEdge) : null,
          resize_mode: longEdge ? "long_edge" : "none",
          sharpen,
          xmp,
        }),
      })
      setMessage(`Saved ${saved.name}.`)
      setName("")
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save that preset.")
    }
  }

  async function remove(id: string) {
    setError(null)
    try {
      await api(`/export/delivery/presets/${id}`, { method: "DELETE" })
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete that preset.")
    }
  }

  return (
    <section className="mt-10" data-testid="export-presets">
      <h2 className="text-[18px] font-medium">Export delivery</h2>
      <p className="mt-1 text-[13px] text-[var(--muted)]">Sizes used by the Export dialog. Built-in presets stay. A custom one is stored with this library.</p>
      {error && <p className="mt-3 text-[13px] text-[var(--bad)]">{error}</p>}
      {builtin === null && !error && <p className="mt-3 text-[13px] text-[var(--muted)]">Loading export presets…</p>}
      <ul className="mt-3 divide-y divide-[var(--line)] text-[13px]">
        {(builtin || []).map((item) => (
          <li key={item.id} className="py-2" data-testid={`delivery-${item.id}`}>
            <span className="text-[var(--ink)]">{item.name}</span>
            <span className="mt-0.5 block text-[12px] text-[var(--faint)]">{describePreset(item)}</span>
          </li>
        ))}
        {custom.map((item) => (
          <li key={item.id} className="flex items-center justify-between gap-3 py-2">
            <span>
              <span className="text-[var(--ink)]">{item.name}</span>
              <span className="mt-0.5 block text-[12px] text-[var(--faint)]">Custom · {describePreset(item)}</span>
            </span>
            <Button size="sm" data-testid={`delivery-delete-${item.id}`} onClick={() => void remove(item.id)}>
              Delete
            </Button>
          </li>
        ))}
      </ul>
      <h3 className="mt-5 text-[13px] font-medium">Custom preset</h3>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <Input data-testid="custom-preset-name" value={name} placeholder="Name" onChange={(event) => setName(event.target.value)} />
        <select
          data-testid="custom-preset-format"
          className="h-9 rounded-md border border-[var(--line)] bg-black/30 px-2 text-[13px]"
          value={format}
          aria-label="File format"
          onChange={(event) => {setFormat(event.target.value); setProfile("srgb")}}
        >
          <option value="jpeg">JPEG</option>
          <option value="tiff">TIFF</option>
          <option value="xmp">XMP</option>
        </select>
        {format === "jpeg" && <Input aria-label="JPEG quality" data-testid="custom-preset-quality" type="number" min={1} max={100} value={quality} onChange={(event) => setQuality(Number(event.target.value))} />}
        {format === "tiff" && <select aria-label="TIFF color profile" value={profile} onChange={event=>setProfile(event.target.value)}
          className="h-9 rounded-md border border-[var(--line)] bg-black/30 px-2 text-[13px]">
          <option value="srgb">sRGB · 16-bit</option>
          {builtin?.some(item=>item.icc==="display-p3") && <option value="display-p3">Display P3 · 16-bit</option>}
        </select>}
        {format !== "xmp" && <Input aria-label="Long edge in pixels" data-testid="custom-preset-edge" value={longEdge} placeholder="Long edge px, blank for full" onChange={(event) => setLongEdge(event.target.value)} />}
      </div>
      {format !== "xmp" && <>
      <label className="mt-2 flex items-center gap-2 text-[12px] text-[var(--muted)]">
        <input data-testid="custom-preset-xmp" type="checkbox" checked={xmp} onChange={(event) => setXmp(event.target.checked)} />
        Write an XMP sidecar with the file
      </label>
      <label className="mt-2 block text-[12px] text-[var(--muted)]">
        Screen sharpen
        <select
          data-testid="custom-preset-sharpen"
          className="mt-1 h-9 w-full rounded-md border border-[var(--line)] bg-black/30 px-2 text-[13px]"
          value={sharpen}
          onChange={(event) => setSharpen(event.target.value)}
        >
          <option value="off">Off</option>
          <option value="low">Low</option>
          <option value="standard">Standard</option>
          <option value="high">High</option>
        </select>
      </label>
      </>}
      {message && <p className="mt-2 text-[13px] text-[var(--good)]">{message}</p>}
      <Button className="mt-3" data-testid="custom-preset-save" disabled={!name.trim()} onClick={() => void save()}>
        Save preset
      </Button>
    </section>
  )
}
