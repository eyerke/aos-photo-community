import { PhotoJump } from "../cull/PhotoJump.tsx"
import {EditReview, ReviewDock} from "../cull/PhotoDecision.tsx"
import {reviewKey, usePhotoDecision, useAutoAdvance, type Decision} from "../cull/usePhotoDecision.tsx"
import { FitPhoto } from "../components/FitPhoto.tsx"
import {filterSummary,groupIndex,matchingFrames,useReviewState} from "../cull/review.ts"
import { useLibraryPlace } from "../lib/library.ts"
import { FaceCompare, type FaceBox } from "../edit/FaceCompare.tsx"
import { PhotoCritique } from "../components/PhotoCritique.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { ChevronLeft, ChevronRight, Undo2, Redo2, ChevronDown, PanelRight, RotateCcw, SlidersHorizontal, Crop, Bandage, ScanFace, ChartSpline, Palette, Ellipsis, LayoutGrid, Download, Sparkles, History, Columns2, SquareSplitHorizontal } from "lucide-react"
import { ProofSheet } from "../edit/ProofSheet.tsx"
import * as Slider from "@radix-ui/react-slider"
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { useNavigate, useParams, useSearchParams } from "react-router-dom"

import { ColorGradingPanel } from "../components/ColorGradingPanel.tsx"
import { DevelopCanvas, type ViewMode } from "../edit/DevelopCanvas.tsx"
import type { Inspection } from "../cull/geometry.ts"
import { Histogram } from "../components/Histogram.tsx"
import { JobProgress } from "../components/JobProgress.tsx"
import { SnapshotsPanel } from "../components/SnapshotsPanel.tsx"
import { usePortraitTouchUp } from "../components/usePortraitTouchUp.ts"
import { TouchUpPanel, TouchUpStage } from "../components/PortraitTouchUp.tsx"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { copy } from "../copy.ts"
import { Filmstrip } from "../cull/board.tsx"
import { api, cancelJob, previewUrl, renderUrl, waitJob, type Frame, type IntensityResult, type Job, type LocalAdjust, type LocalAdjustResult, type MatchLookResult, type Prediction, type PresetInfo, type SliderRow, type SmartCropResult, type StraightenResult } from "../lib/api.ts"
import { formatSlider } from "../lib/format.ts"
import { typingTarget } from "../shortcuts.tsx"
import { ExportDialog } from "./export-dialog.tsx"
import { GeometryPanel, StageImage } from "./geometry-tools.tsx"
import { emptyRecipe, recipeFrom, type CropRecipe } from "../edit/recipe.ts"
import { allGroups, type SyncGroupId } from "../edit/groups.ts"
import { SelectiveSyncModal } from "../edit/SelectiveSync.tsx"
import { ToneCurveEditor } from "../edit/ToneCurveEditor.tsx"

const LABELS: Record<string, string> = {
  Exposure2012: "Exposure",
  Contrast2012: "Contrast",
  Highlights2012: "Highlights",
  Shadows2012: "Shadows",
  Whites2012: "Whites",
  Blacks2012: "Blacks",
  Texture: "Texture",
  Clarity2012: "Clarity",
  Dehaze: "Dehaze",
  Vibrance: "Vibrance",
  Saturation: "Saturation",
  Temperature: "Temp",
  Tint: "Tint",
  CropAngle: "Straighten",
}

const GROUPS: [string, string[]][] = [
  ["Tone", ["Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012"]],
  ["White balance", ["Temperature", "Tint"]],
  ["Presence", ["Texture", "Clarity2012", "Dehaze", "Vibrance", "Saturation"]],
]

const CORE = [
  "Exposure2012",
  "Contrast2012",
  "Highlights2012",
  "Shadows2012",
  "Whites2012",
  "Blacks2012",
  "Temperature",
  "Tint",
  "Vibrance",
  "Saturation",
]

const TONE = ["Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012"]
const WHITE_BALANCE = ["Temperature", "Tint"]
const COLOR = ["Vibrance", "Saturation", "Texture", "Clarity2012", "Dehaze"]
const PRESENCE = ["Vibrance", "Saturation"]
const CLIP_KEY = "aos-edit-clipboard"
const COPY_GROUPS: { id: string; label: string; names: string[] }[] = [
  { id: "wb", label: "White Balance", names: WHITE_BALANCE },
  { id: "tone", label: "Exposure/Tone", names: TONE },
  { id: "color", label: "Color", names: COLOR },
]

type Adjustment = {name: string; value: number | null}
type Change = {before: Adjustment; after: Adjustment}
type SliderHistory = { past: Change[]; future: Change[]; signature: string }

function sliderSignature(p: Prediction) {
  return JSON.stringify([p.prediction_id, p.sliders.map(r => [r.name, r.predicted, r.override, r.value, r.locked])])
}

function adjustmentValue({ name, value }: Adjustment) {
  return value === null ? "AI" : formatSlider(name, value)
}

function adjustmentTitle(action: string, change?: Change) {
  if (!change) return action + " adjustment"
  const target = action === "Undo" ? change.before : change.after
  return action + " · " + (LABELS[target.name] || target.name) + " → " + adjustmentValue(target)
}

type Clip = { sliders: string[]; values: Record<string, number> }

function readClip(): Clip | null {
  try {
    const raw = sessionStorage.getItem(CLIP_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Clip
    if (!parsed?.values || !parsed.sliders?.length) return null
    return parsed
  } catch {
    return null
  }
}

function formatDelta(name: string, delta: number): string {
  if (Math.abs(delta) < 1e-6) return "on the AI baseline"
  if (name === "Temperature") {
    const rounded = Math.round(delta)
    const sign = rounded > 0 ? "+" : "−"
    return `${sign}${Math.abs(rounded)} K from AI`
  }
  return `${formatSlider(name, delta)} from AI`
}

export function EditPage() {
  const {shootId} = useParams()
  return <EditWorkspace key={shootId}/>
}

function EditWorkspace() {
  const { shootId = "", frameId } = useParams()
  const navigate = useNavigate()
  const [frames, setFrames] = useState<Frame[] | null>(null)
  const decision = usePhotoDecision(shootId, updated =>
    setFrames(current=>current && current.map(item=>item.id===updated.id ? {...item,...updated} : item)))
  const [prediction, setPrediction] = useState<Prediction | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  useEffect(()=>{
    if(!notice) return
    const timer = window.setTimeout(()=>setNotice(null),5000)
    return ()=>window.clearTimeout(timer)
  },[notice])
  const [view, setView] = useState<ViewMode>("after")
  const [rev, setRev] = useState(0)
  const staging = useRef(false)
  const [exported, setExported] = useState<string | null>(null)
  const review = useReviewState(shootId)
  const reviewPinKey = "aos-review-pin:"+shootId
  const [reviewPinned,setReviewPinned] = useState(()=>{
    try { return sessionStorage.getItem(reviewPinKey)==="1" } catch { return false }
  })
  const [advanceReview,setAdvanceReview] = useState(false)
  const batch = review?.batch
  const [selection, setSelected] = useState<string[]>(() => batch ?? (frameId ? [frameId] : []))
  const [applyOpen, setApplyOpen] = useState(false)
  const [applyMode, setApplyMode] = useState<"absolute" | "delta">("absolute")
  const [applyNote, setApplyNote] = useState<string | null>(null)
  const [applying, setApplying] = useState(false)
  const [styleNote, setStyleNote] = useState<string | null>(null)
  const [copyOpen, setCopyOpen] = useState(false)
  const [syncOpen, setSyncOpen] = useState(false)
  const [copyPicked, setCopyPicked] = useState<string[]>(CORE)
  const [syncPicked, setSyncPicked] = useState<string[]>(CORE)
  const [source,setSource] = useState<{id:string;groups:Record<SyncGroupId,boolean>}>()
  const [clip, setClip] = useState<Clip | null>(() => readClip())
  const [autoSync, setAutoSync] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [tool, setTool] = useState<"adjust" | "crop" | "heal" | "touchup" | "curves" | "color">("adjust")
  const [colorSrc, setColorSrc] = useState<string | null>(null)
  const [searchParams] = useSearchParams()
  const [selectiveMode, setSelectiveMode] = useState<"copy" | "sync">("copy")
  const [selectiveOpen, setSelectiveOpen] = useState(false)
  const [selectiveGroups, setSelectiveGroups] = useState<Record<SyncGroupId, boolean>>(allGroups(true))
  const [recipe, setRecipe] = useState<CropRecipe>(emptyRecipe())
  const [healSize, setHealSize] = useState(0.04)
  const [healFeather, setHealFeather] = useState(0.45)
  const [straightenDrag, setStraightenDrag] = useState(false)
  const [savingColor, setSavingGrade] = useState(false)
  const [savingLocal, setSavingLocal] = useState(false)
  const [pendingWrites, setPendingWrites] = useState(0)
  const [modifiedOnly, setModifiedOnly] = useState(false)
  const [collapsed, setCollapsed] = useState<string[]>([])
  const writes = useRef(new Map<string, Promise<Prediction>>())
  const savingGrade = decision.pending > 0 || savingColor || savingLocal || syncing || pendingWrites > 0
  const [localRevisions, setLocalRevisions] = useState<Record<string, number>>({})
  const [looksOpen, setLooksOpen] = useState(false)
  const [actionsOpen, setActionsOpen] = useState(false)
  const [panelOpen, setPanelOpen] = useState(true)
  const [faceBoxes, setFaceBoxes] = useState<FaceBox[]>([])
  const [faceIndex,setFaceIndex] = useState(0)
  const [compareFaces, setCompareFaces] = useState(false)
  const [reviewFrame, setReviewFrame] = useState("")
  const [proofDraft, saveProofDraft] = useState<{ key: string; ids: Set<string> } | null>(null)
  const [proofOpen, setProofOpen] = useState(() => searchParams.get("review") === "1")
  const [delivery, setDelivery] = useState<string[]>([])
  const [exportOpen, setExportOpen] = useState(false)
  const [styleIntensity, setStyleIntensity] = useState(100)
  const [localAdjust, setLocalAdjust] = useState<LocalAdjust>({ face_light: 0, subject: 0, background: 0, skin: 0, enabled: true })
  const [looks, setLooks] = useState<PresetInfo[]>([])
  const refinement = filterSummary(review?.refine)
  const filtered = !!review && (!!batch || !!refinement || review.filter!=="all" || review.v2Filter!=="all" || !!review.query.trim())
  const [scope, setScope] = useState(batch ? "selection" : filtered ? "review" : "shoot")
  const [wasFiltered,setWasFiltered] = useState(filtered)
  if(wasFiltered!==filtered) {
    setWasFiltered(filtered)
    setScope(filtered ? "review" : "photo")
    setSelected(frameId ? [frameId] : [])
  }
  const queue = useMemo(()=>filtered && review && frames
    ? matchingFrames(frames,groupIndex(frames),review) : frames ?? [],[filtered,review,frames])
  // Only pass IDs from the loaded shoot to batch operations. Keep the
  // working set stable while inspecting individual photos in the filmstrip.
  const selected = useMemo(()=>{
    if (!batch) return selection
    const ids = new Set(selection)
    return queue.filter(frame=>ids.has(frame.id)).map(frame=>frame.id)
  },[batch,selection,queue])
  const inspector = useRef<HTMLElement>(null)
  const stylePanel = useRef<HTMLDivElement>(null)
  const [editing, setEditing] = useState(false)
  const runningEdit = useRef<AbortController | null>(null)
  useEffect(() => () => runningEdit.current?.abort(), [shootId])
  const [shootLook, setShootLook] = useState("ey@1.0.0")
  const [pendingLook, setPendingLook] = useState<string>()
  const [lookId, lookVersion] = (pendingLook ?? prediction?.preset ?? shootLook).split("@")
  const holdView = useRef<ViewMode | null>(null)
  const [peekBefore, setPeekBefore] = useState(false)
  const [scale,setScale] = useState<Inspection["scale"]>(0)
  const [copyCrop, setCopyCrop] = useState(true)
  const [copyTouch, setCopyTouch] = useState(false)
  const [syncCrop, setSyncCrop] = useState(true)
  const [syncTouch, setSyncTouch] = useState(false)
  const [histories, setHistories] = useState(() => new Map<string, SliderHistory>())
  function forgetSteps(ids: string[]) {
    setHistories(current => {
      if (!ids.some(id => current.has(id))) return current
      const next = new Map(current)
      ids.forEach(id => next.delete(id))
      return next
    })
  }
  const [showSteps, setShowSteps] = useState(false)
  const geometry = useRef(new Map<string, symbol>())
  const predGen = useRef(0)
  const healPast = useRef<CropRecipe["spots"][]>([])
  const activeId = frameId || frames?.[0]?.id
  const steps = activeId ? histories.get(activeId) : undefined
  const previous = steps?.past.at(-1)
  const nextStep = steps?.future.at(-1)
  const position = useMemo(()=>queue.findIndex(f=>f.id===activeId),[queue,activeId])
  function visit(id:string) {
    if(id===activeId) return
    if (!batch || !selected.length) setSelected([id])
    navigate(`/shoots/${shootId}/edit/${id}`,{state:{review},replace:true})
  }
  function showShoot() {
    setScope("photo")
    setSelected(activeId ? [activeId] : [])
    navigate(`/shoots/${shootId}/edit/${activeId}`,{replace:true,state:null})
  }
  const activeIndex = useMemo(() => frames?.findIndex(f => f.id === activeId) ?? -1, [frames, activeId])
  // A rating can remove the current frame from a filtered strip. Stay on
  // the grade, and keep both arrows anchored at its original shoot position.
  const cursor = useMemo(()=>{
    if (position >= 0 || !frames || activeIndex < 0) return position
    let offset = 0
    for (let i=0; i<activeIndex; i++) {
      if (queue[offset]?.id === frames[i].id) offset++
    }
    return offset
  },[position,frames,activeIndex,queue])
  const priorPhoto = queue[cursor-1]
  const nextPhoto = queue[position < 0 ? Math.max(0,cursor) : position+1]
  const afterReview = useAutoAdvance(activeId,reviewPinned && advanceReview,tool)
  function togglePin() {
    try {
      if(reviewPinned) sessionStorage.removeItem(reviewPinKey)
      else sessionStorage.setItem(reviewPinKey,"1")
    } catch { /* Keep the current workspace usable without session storage. */ }
    setReviewPinned(!reviewPinned)
    setAdvanceReview(false)
  }
  function flagCurrent(body:Decision) {
    const frame=frames?.[activeIndex]
    if(!frame || editing) return
    decision.save(frame,body,afterReview(()=>{
      if(!nextPhoto) return
      if(!batch) setSelected(current=>current.length===1 && current[0]===frame.id ? [nextPhoto.id] : current)
      navigate(`/shoots/${shootId}/edit/${nextPhoto.id}`,{state:{review},replace:true})
    }))
  }
  useLibraryPlace(shootId, proofOpen ? undefined : activeId, "edit", activeIndex,review)
  const touch = usePortraitTouchUp(tool === "touchup" ? activeId : undefined)
  const sourceFrame = useMemo(()=>source && frames?.find(f=>f.id===source.id),[frames,source])
  const destinations = (selected.length ? selected : activeId ? [activeId] : []).filter(id=>id!==source?.id)
  const primaryId = activeId && selected.includes(activeId) ? activeId : selected[0]
  const faceReady = !!(prediction && faceBoxes.length && tool === "adjust" &&
    !recipe.crop && !recipe.angle && !recipe.rotation && !recipe.flip_h && !recipe.flip_v)
  const inspecting = compareFaces && faceReady
  function stepFace(delta:number) {
    if(faceBoxes.length) setFaceIndex(i=>(i+delta+faceBoxes.length)%faceBoxes.length)
  }
  const stageTool: "adjust" | "crop" | "heal" = tool === "crop" || tool === "heal" ? tool : "adjust"
  const canZoom = stageTool==="adjust" && !inspecting && tool!=="touchup"
  // Only invalidate the edited photo when a local adjustment is committed.
  function refreshPhoto(id: string) {
    setLocalRevisions(prev => ({...prev, [id]:(prev[id] ?? 0)+1}))
  }
  const renderRevision = (id: string) => rev + (localRevisions[id] ?? 0)
  const afterSrc = tool === "color" && colorSrc ? colorSrc : activeId ? renderUrl(activeId, "after", renderRevision(activeId), tool !== "crop") : ""

  async function loadFrames() {
    const payload = await api<{ frames: Frame[] }>(`/shoots/${shootId}/frames`)
    setFrames(payload.frames)
    const id = frameId || payload.frames[0]?.id
    if (id && id !== frameId) navigate(`/shoots/${shootId}/edit/${id}${searchParams.size ? "?"+searchParams.toString() : ""}`, { replace: true })
    if (id) await loadPrediction(id)
    else setPrediction(null)
  }

  async function loadPrediction(id: string) {
    if (liveId.current && liveId.current !== id) return
    const gen = ++predGen.current
    // Returning to a frame must read its last completed adjustment.
    await writes.current.get(id)
    if (gen !== predGen.current) return
    const detail = await api<Frame & { prediction: Prediction | null }>(`/frames/${id}`)
    if (gen !== predGen.current || liveId.current !== id) return
    setFaceBoxes((detail.faces ?? []).flatMap(f => f.main && f.bbox?.length === 4 &&
      f.bbox.every(Number.isFinite) && f.bbox[2] > 0 && f.bbox[3] > 0 ? [f.bbox] : [])
      .sort((a,b) => a[0] - b[0]))
    // A sync, snapshot or another editor may have replaced this frame's grade.
    setHistories(current => {
      const saved = current.get(id)
      if (!saved || (detail.prediction && saved.signature === sliderSignature(detail.prediction))) return current
      const next = new Map(current)
      next.delete(id)
      return next
    })
    setPrediction(detail.prediction)
    setStyleIntensity(Math.round((detail.prediction?.intensity ?? 1) * 100))
    const local = detail.prediction?.local
    setLocalAdjust({
      face_light: Number(local?.face_light) || 0,
      subject: Number(local?.subject) || 0,
      background: Number(local?.background) || 0,
      skin: Number(local?.skin) || 0,
      enabled: local?.enabled !== false,
    })
  }

  useEffect(() => {
    const request = new AbortController()
    void api<{frames:Frame[]}>(`/shoots/${shootId}/frames`, {signal:request.signal})
      .then(({frames}) => {
        if (request.signal.aborted) return
        setFrames(frames)
      })
      .catch((err:Error) => { if(!request.signal.aborted) setError(err.message) })
    return () => request.abort()
  }, [shootId])

  useEffect(() => {
    if (!frameId && activeId) {
      navigate(`/shoots/${shootId}/edit/${activeId}${searchParams.size ? "?"+searchParams.toString() : ""}`, {replace:true})
    }
  }, [shootId, activeId, frameId, navigate, searchParams])

  useEffect(() => {
    void api<{ preset_id?: string; preset_version?: string }>(`/shoots/${shootId}`)
      .then((shoot) => {
        if (shoot.preset_id) setShootLook(shoot.preset_id + "@" + (shoot.preset_version || "1.0.0"))
      })
      .catch(() => undefined)
    void api<{ presets: PresetInfo[] }>("/presets")
      .then((payload) => {
        const active = payload.presets.filter((preset) => preset.status === "active")
        const unique = new Map<string, PresetInfo>()
        for (const preset of active) unique.set(preset.id, preset)
        setLooks([...unique.values()])
      })
      .catch(() => undefined)
  }, [shootId])

  const [shownFrame, setShownFrame] = useState(frameId)
  if (shownFrame !== frameId) {
    setShownFrame(frameId)
    setModifiedOnly(false)
    setCompareFaces(false)
    setFaceBoxes([])
    setFaceIndex(0)
    setScale(0)
    setPendingLook(undefined)
    setPrediction(null)
    if (frameId && !batch && !selected.length) setSelected([frameId])
  }

  useEffect(() => {
    if (!frameId) return
    healPast.current = []
    sessionStorage.setItem("aos-active-frame", frameId)
    void loadPrediction(frameId).catch((err: Error) => setError(err.message))
  }, [frameId])

  const panel = searchParams.get("panel")
  const [lastPanel, setLastPanel] = useState<string | null>(null)
  if (panel !== lastPanel) {
    setLastPanel(panel)
    if (panel === "curves") setTool("curves")
    if (panel === "portrait") setTool("touchup")
  }

  useEffect(() => {
    if (activeId && geometry.current.has(activeId)) return
    setRecipe(recipeFrom(prediction?.crop))
  }, [activeId, prediction?.prediction_id, prediction?.crop])

  // Reserve the photo's place in the write queue immediately. Coalesce
  // drag events for that photo only, even if the user moves to another one.
  function commitGeometry(next: CropRecipe, remember = true) {
    const id = activeId
    if (!id || prediction?.frame_id !== id) return
    if (remember && tool === "heal") healPast.current.push(recipe.spots)
    setRecipe(next)
    const ticket = Symbol()
    geometry.current.set(id, ticket)
    const delay = new Promise<void>(resolve => window.setTimeout(resolve, 160))
    const pending = writes.current.get(id) ?? Promise.resolve(prediction)
    const task = pending.then(async current => {
      await delay
      if (geometry.current.get(id) !== ticket) return current
      let updated = current
      try {
        const {aspect, portrait, angle, rotation, flip_h, flip_v, crop, spots} = next
        updated = await api<Prediction>(`/frames/${id}/geometry`, {
          method: "POST",
          body: JSON.stringify({aspect, portrait, angle, rotation, flip_h, flip_v, crop, spots}),
        })
      } catch (err) {
        setError((frames?.find(f => f.id === id)?.filename ?? "Crop") + " · " + (err instanceof Error ? err.message : "The crop did not save."))
      }
      if (geometry.current.get(id) === ticket) {
        geometry.current.delete(id)
        if (updated !== current) refreshPhoto(id)
        if (liveId.current === id) {
          setRecipe(recipeFrom(updated.crop))
          setPrediction(updated)
        }
      }
      return updated
    })
    void trackWrite(id, task)
  }

  function swapOrientation() {
    if (tool !== "crop") return
    commitGeometry({ ...recipe, portrait: !recipe.portrait })
  }

  useLayoutEffect(() => {
    function onShortcut(event: Event) {
      if (document.querySelector('[role="dialog"]')) return
      const name = (event as CustomEvent<string>).detail
      if (pendingWrites && ["copy-edits","paste-edits","sync-edits","write","apply-scene","apply-selection"].includes(name)) return
      if (name === "run-edit") void runEdit()
      if (name === "write") void exportXmp()
      if (name === "apply-scene") void applyScene()
      if (name === "apply-selection") setApplyOpen(true)
      if (name === "select-all") { setScope("selection"); setSelected(queue.map(frame=>frame.id)) }
      if (name === "select-none") setSelected([])
      if (name === "toggle-before") setView((current) => (current === "before" ? "after" : "before"))
      if (name === "hold-before" || name === "peek-before") {
        if (!holdView.current) holdView.current = view
        setPeekBefore(true)
        setView("before")
      }
      if (name === "release-before") {
        setPeekBefore(false)
        if (holdView.current) setView(holdView.current)
        holdView.current = null
      }
      if (name === "compare") {
        setCompareFaces(false)
        if(tool==="touchup") setTool("adjust")
        setView(current=>current==="side" ? "after" : "side")
      }
      if (name === "undo-edit") void undoEdit()
      if (name === "redo-edit") void redoEdit()
      if (name === "edit-zoom" && canZoom) setScale(current=>current ? 0 : 1)
      if (name === "copy-edits") openSelective("copy")
      if (name === "paste-edits") void pasteEdits()
      if (name === "sync-edits") openSelective("sync")
      if (name === "crop-tool") {
        setTool((current) => (current === "crop" ? "adjust" : "crop"))
        setView("after")
      }
      if (name === "heal-tool") {
        setTool((current) => (current === "heal" ? "adjust" : "heal"))
        setView("after")
      }
      if (name === "crop-orient") swapOrientation()
    }
    window.addEventListener("aos-shortcut", onShortcut)
    return () => window.removeEventListener("aos-shortcut", onShortcut)
  })

  function namesOnFrame() {
    const present = new Set((prediction?.sliders || []).map((row) => row.name))
    const extras = [...present].filter((name) => !CORE.includes(name) && LABELS[name])
    return [...CORE.filter((name) => present.has(name)), ...extras]
  }

  function openCopy() {
    openSelective("copy")
  }

  function openSelective(mode: "copy" | "sync") {
    if (!prediction) {
      setNotice("Run edit before copying adjustments.")
      return
    }
    if (mode === "sync" && selected.length < 2) {
      setNotice("Select at least two photos to sync.")
      return
    }
    setSelectiveMode(mode)
    setSelectiveGroups({...allGroups(true),heal:false,crop_straighten:false,local_masks:false})
    setSelectiveOpen(true)
    if (mode === "copy") setCopyOpen(false)
    else setSyncOpen(false)
  }

  const picks = queue.filter(frame => frame.pick === 1).map(frame => frame.id)
  const editIds = scope === "review" ? queue.map(f=>f.id) : scope === "picks" ? picks : scope === "selection" ? selected :
    scope === "photo" ? (activeId ? [activeId] : []) : undefined
  const editCount = editIds?.length ?? frames?.length ?? 0

  async function runEdit() {
    if (runningEdit.current || !editCount || savingGrade) return
    const controller = new AbortController()
    runningEdit.current = controller
    setEditing(true)
    setError(null)
    setExported(null)
    setNotice(null)
    try {
      const created = await api<{ job_id: string }>(`/shoots/${shootId}/edit`, {
        method: "POST",
        body: JSON.stringify({
          preset: lookId, version: lookVersion, frame_ids: editIds,
          intensity: styleIntensity / 100,
        }),
      })
      await waitJob(created.job_id, setJob, controller.signal)
      if (controller.signal.aborted) return
      if (editIds) forgetSteps(editIds)
      else setHistories(new Map())
      setPendingLook(undefined)
      if (!editIds) setShootLook(lookId + "@" + lookVersion)
      await loadFrames()
      setRev((value) => value + 1)
      if (editIds?.length && activeId && !editIds.includes(activeId)) {
        visit(editIds[0])
      }
      if (editIds) setNotice(`Edited ${editCount} ${editCount === 1 ? "photo" : "photos"}.`)
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      runningEdit.current = null
      setEditing(false)
    }
  }

  async function pushEdits(opts: {
    sourceId: string
    frameIds: string[]
    sliders: string[]
    values?: Record<string, number>
    quiet?: boolean
    verb?: string
  }) {
    const targets = [...new Set(opts.frameIds)].filter((id) => opts.values || id !== opts.sourceId)
    if (!opts.sourceId || opts.sliders.length === 0 || targets.length === 0) {
      if (!opts.quiet) setNotice("Nothing to sync.")
      return null
    }
    const result = await api<{ applied: string[]; xmp_files: string[] }>(`/shoots/${shootId}/sync-edits`, {
      method: "POST",
      body: JSON.stringify({
        source_id: opts.sourceId,
        frame_ids: targets,
        sliders: opts.sliders,
        mode: "absolute",
        ...(opts.values ? { values: opts.values } : {}),
        write_xmp: true,
      }),
    })
    forgetSteps(result.applied)
    if (liveId.current && result.applied.includes(liveId.current)) await loadPrediction(liveId.current)
    setRev((value) => value + 1)
    const files = result.xmp_files?.length ?? 0
    if (!opts.quiet) {
      const verb = opts.verb || "Synced"
      const count = result.applied.length
      setNotice(
        count
          ? `${verb} ${count} ${count === 1 ? "photo" : "photos"}. ${files} ${files === 1 ? "sidecar" : "sidecars"} staged.`
          : "No unlocked slider changed.",
      )
    }
    setError(null)
    return result
  }

  function undoEdit() {
    if (editing || savingGrade) return
    const change = previous
    if (change) return saveSlider(change.before, "undo")
    setNotice("Nothing to undo.")
  }

  function redoEdit() {
    if (editing || savingGrade) return
    const change = nextStep
    if (change) return saveSlider(change.after, "redo")
    setNotice("Nothing to redo.")
  }

  // Serialize writes per photo. A late reply may update its own history but
  // must never replace the values or preview of a different photo.
  async function saveSlider(edit: Adjustment, action: "set" | "undo" | "redo" | "restore" = "set") {
    const id = activeId
    if (!id || !prediction || prediction.frame_id !== id) return
    const pending = writes.current.get(id)
    if (pending && action !== "set") return
    const {name, value} = edit
    const task = (pending ?? Promise.resolve(prediction)).then(async current => {
      const row = current.sliders.find(item => item.name === name)
      if (!row || row.locked) return current
      const wasAI = row.override == null && row.value === row.predicted
      if ((action === "set" || action === "restore") && (row.value === value || (value === null && wasAI))) return current
      try {
        const updated = await api<Prediction>(value === null ? `/frames/${id}/reset-slider` : `/shoots/${shootId}/overrides`, {
          method: "POST",
          body: JSON.stringify(value === null ? {slider:name} : {frame_id:id, slider:name, value}),
        })
        setHistories(cache => {
          const saved = cache.get(id)
          const past = saved?.past.slice() ?? []
          const future = saved?.future.slice() ?? []
          if (action === "undo") {
            if (past.at(-1)?.before !== edit) return cache
            future.push(past.pop()!)
          } else if (action === "redo") {
            if (future.at(-1)?.after !== edit) return cache
            past.push(future.pop()!)
          } else {
            past.push({before: {name, value: wasAI ? null : row.value}, after: edit})
            if (past.length > 100) past.shift()
            future.length = 0
          }
          // Keep the 200 most recently adjusted photos in this editor session.
          const next = new Map(cache)
          next.delete(id)
          next.set(id, {past, future, signature: sliderSignature(updated)})
          if (next.size > 200) next.delete(next.keys().next().value!)
          return next
        })
        refreshPhoto(id)
        if (liveId.current === id) {
          setPrediction(updated)
          setError(null)
        }
        if (autoSync && action === "set" && value !== null && selected.length >= 2) {
          const others = selected.filter(item => item !== id)
          try {
            if (others.length) await pushEdits({sourceId:id, frameIds:others, sliders:[name], quiet:true})
          } catch {
            setError("Adjustment saved. Couldn’t sync the other photos.")
          }
        }
        return updated
      } catch (err) {
        const file = frames?.find(f => f.id === id)?.filename
        setError([file, err instanceof Error ? err.message : copy["E-EDT-01"]].filter(Boolean).join(" · "))
        return current
      }
    })
    await trackWrite(id, task)
  }

  async function trackWrite(id: string, task: Promise<Prediction>) {
    setPendingWrites(n => n + 1)
    writes.current.set(id, task)
    try {
      await task
    } finally {
      if (writes.current.get(id) === task) writes.current.delete(id)
      setPendingWrites(n => n - 1)
    }
  }

  async function resetRaw() {
    const id = frameId || activeId
    if (!id) return
    try {
      const next = await api<Prediction>(`/frames/${id}/reset-raw`, { method: "POST" })
      forgetSteps([id])
      if (liveId.current !== id) return
      setPrediction(next)
      setLocalAdjust(current => ({ ...current, face_light: next.local?.face_light ?? 0 }))
      setRev((value) => value + 1)
      setError(null)
      setNotice("Sliders are at the camera raw base.")
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function resetAi() {
    const id = frameId || activeId
    if (!id) return
    try {
      const next = await api<Prediction>(`/frames/${id}/reset`, { method: "POST" })
      forgetSteps([id])
      if (liveId.current !== id) return
      setPrediction(next)
      setLocalAdjust(current => ({ ...current, face_light: next.local?.face_light ?? 0 }))
      setRev((value) => value + 1)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function confirmSelective() {
    if (!prediction || !activeId || savingGrade || editing) return
    if (selectiveMode === "copy") {
      setSource({id:activeId,groups:selectiveGroups})
      setClip(null)
      setSelectiveOpen(false)
      setNotice("Settings source · "+frames?.find(f=>f.id===activeId)?.filename)
      return
    }
    const sourceId = primaryId || activeId
    const others = selected.filter((id) => id !== sourceId)
    setSyncing(true)
    try {
      const result = await api<{ applied: string[] }>(`/shoots/${shootId}/selective-sync`, {
        method: "POST",
        body: JSON.stringify({ source_id: sourceId, frame_ids: others, groups: selectiveGroups }),
      })
      setSelectiveOpen(false)
      setRev((value) => value + 1)
      forgetSteps(result.applied)
      if(liveId.current && result.applied.includes(liveId.current)) await loadPrediction(liveId.current)
      setNotice(`Synced ${result.applied.length} ${result.applied.length === 1 ? "photo" : "photos"}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      setSyncing(false)
    }
  }

  function confirmCopy() {
    if (!prediction) return
    const values: Record<string, number> = {}
    for (const name of copyPicked) {
      const row = prediction.sliders.find((item) => item.name === name)
      if (row) values[name] = row.value
    }
    const next = { sliders: Object.keys(values), values }
    if (!next.sliders.length) {
      setNotice("Choose at least one adjustment to copy.")
      return
    }
    sessionStorage.setItem(CLIP_KEY, JSON.stringify(next))
    setSource(undefined)
    setClip(next)
    setCopyOpen(false)
    setNotice(`Copied ${next.sliders.length} adjustments.`)
  }

  async function pasteEdits() {
    if (syncing || editing || savingGrade) return
    if (source) {
      if (!sourceFrame || !destinations.length) return setNotice("Select a different photo to paste onto.")
      setSyncing(true)
      try {
        const {applied} = await api<{applied:string[]}>(`/shoots/${shootId}/selective-sync`, {
          method:"POST", body:JSON.stringify({source_id:source.id,frame_ids:destinations,groups:source.groups})
        })
        forgetSteps(applied)
        for(const id of applied) refreshPhoto(id)
        if(liveId.current && applied.includes(liveId.current)) {
          await loadPrediction(liveId.current)
        }
        setNotice(applied.length ? `Applied settings to ${applied.length} of ${destinations.length}.` : "No matching adjustments were applied.")
      } catch(err) {
        setError(err instanceof Error ? err.message : copy["E-EDT-01"])
      } finally {setSyncing(false)}
      return
    }
    const stored = clip ?? readClip()
    if (!stored || !activeId) {
      setNotice("Copy adjustments first.")
      return
    }
    setSyncing(true)
    try {
      const ids = selected.length >= 2 ? selected : [activeId]
      await pushEdits({ sourceId: activeId, frameIds: ids, sliders: stored.sliders, values: stored.values, verb: "Pasted" })
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      setSyncing(false)
    }
  }

  async function confirmSync() {
    if (!primaryId) return
    const others = selected.filter((id) => id !== primaryId)
    setSyncing(true)
    try {
      await pushEdits({ sourceId: primaryId, frameIds: others, sliders: syncPicked })
      setSyncOpen(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      setSyncing(false)
    }
  }

  async function matchScene() {
    const frame = (frames ?? []).find((item) => item.id === primaryId)
    if (!primaryId || !frame?.scene_id) {
      setNotice("This photo is not in a scene yet.")
      return
    }
    const mates = (frames ?? []).filter((item) => item.scene_id === frame.scene_id && item.id !== primaryId).map((item) => item.id)
    if (!mates.length) {
      setNotice("No other photo shares this scene.")
      return
    }
    setSyncing(true)
    try {
      await pushEdits({ sourceId: primaryId, frameIds: mates, sliders: ["Exposure2012"] })
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      setSyncing(false)
    }
  }

  async function syncBurst(sliders?: string[]) {
    const frame = (frames ?? []).find((item) => item.id === primaryId)
    if (!primaryId || !frame?.group_id) {
      setNotice("This photo is not in a burst.")
      return
    }
    const mates = (frames ?? []).filter((item) => item.group_id === frame.group_id && item.id !== primaryId).map((item) => item.id)
    if (!mates.length) {
      setNotice("No other photo shares this burst.")
      return
    }
    const names = (sliders && sliders.length ? sliders : namesOnFrame()).filter((name) => namesOnFrame().includes(name))
    setSyncing(true)
    try {
      await pushEdits({ sourceId: primaryId, frameIds: mates, sliders: names.length ? names : CORE })
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      setSyncing(false)
    }
  }

  async function exportXmp() {
    if (staging.current || editing || savingGrade) return
    staging.current = true
    try {
      await stageSidecars()
    } finally {
      staging.current = false
    }
  }

  async function stageSidecars() {
    setError(null)
    setNotice(null)
    try {
      const result = await api<{
        files: string[]
        failures?: { error: string }[]
        clamped?: { frame_id: string }[]
        skipped_unedited?: number
      }>("/write_xmp", {
        method: "POST",
        body: JSON.stringify({ shoot_id: shootId, beside: false }),
      })
      const failed = result.failures?.length ?? 0
      const file = result.files?.[0]
      if (file) setExported(file)
      else setExported(null)
      if (!file && failed === 0) {
        setError(copy["EM-WRT-01"])
        return
      }
      if (failed > 0) {
        setError(copy["E-WRT-01b"].replace("{N}", String(failed)))
      } else if (result.clamped?.length) {
        setNotice(`${copy["E-WRT-03"]} ${copy["E-WRT-03b"]}`)
      }
    } catch (err) {
      setExported(null)
      setError(err instanceof Error ? err.message : copy["E-WRT-01"])
      return
    }
    if (activeId) {
      try {
        await loadPrediction(activeId)
      } catch {
        // The sidecar write already finished. A stale slider read should not hide that path.
      }
    }
  }

  async function setBefore(value: number) {
    const id = frameId || frames?.[0]?.id
    if (!id) return
    try {
      await api(`/shoots/${shootId}/overrides`, {
        method: "POST",
        body: JSON.stringify({ frame_id: id, slider: "Exposure2012", value, phase: "before" }),
      })
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function applyStyleIntensity(pct: number) {
    const id = frameId || activeId
    if (!id || !prediction) {
      setNotice("Run edit before changing style intensity.")
      return
    }
    setStyleIntensity(pct)
    try {
      await api<IntensityResult>(`/shoots/${shootId}/intensity`, {
        method: "POST",
        body: JSON.stringify({ intensity: pct / 100, frame_ids: [id] }),
      })
      await loadPrediction(id)
      setRev((value) => value + 1)
      setNotice(`Style intensity ${pct}%.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function autoStraighten() {
    const id = frameId || activeId
    if (!id) return
    try {
      const remote = await api<StraightenResult>(`/shoots/${shootId}/frames/${id}/auto-straighten`, { method: "POST" })
      if (remote.crop) setRecipe(recipeFrom(remote.crop))
      else if (typeof remote.angle === "number") setRecipe({ ...recipe, angle: remote.angle })
      await loadPrediction(id)
      setRev((value) => value + 1)
      setNotice(remote.apply ? "Auto-straighten applied." : "This frame is already level.")
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function smartCrop() {
    const id = frameId || activeId
    if (!id) return
    try {
      const remote = await api<SmartCropResult>(`/shoots/${shootId}/frames/${id}/smart-crop`, {
        method: "POST",
        body: JSON.stringify({ preset: "rule-of-thirds" }),
      })
      if (remote.recipe) setRecipe(recipeFrom(remote.recipe))
      else if (remote.crop) setRecipe(recipeFrom({ aspect: "free", crop: remote.crop, user: true }))
      await loadPrediction(id)
      setRev((value) => value + 1)
      setNotice("Smart crop applied.")
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function matchLook() {
    const id = primaryId || activeId
    if (!id) return
    const others = selected.filter((item) => item !== id)
    try {
      const remote = await api<MatchLookResult>(`/shoots/${shootId}/match-look`, {
        method: "POST",
        body: JSON.stringify({
          reference_id: id,
          frame_ids: others.length ? others : undefined,
          use_edited: true,
        }),
      })
      if (activeId) await loadPrediction(activeId)
      setRev((value) => value + 1)
      setNotice(remote.count > 0 ? `Matched look on ${remote.count} photo${remote.count === 1 ? "" : "s"}.` : "No other photos to match.")
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  const localQueue = useRef(Promise.resolve())
  const localVersion = useRef(0)
  const liveId = useRef(activeId)
  useLayoutEffect(() => { liveId.current = activeId }, [activeId])
  async function applyLocalAdjust(next: LocalAdjust) {
    const id = frameId || activeId
    if (!id || !prediction) {
      setNotice("Run edit before local adjustments.")
      return
    }
    setLocalAdjust(next)
    setSavingLocal(true)
    const version = ++localVersion.current
    const save = localQueue.current.then(() => api<LocalAdjustResult>(`/shoots/${shootId}/frames/${id}/local-adjust`, {
        method: "POST",
        body: JSON.stringify({
          face_light: next.face_light,
          subject: next.subject,
          background: next.background,
          skin: next.skin,
          enabled: next.enabled !== false,
        }),
      }))
    localQueue.current = save.then(() => {}, () => {})
    try {
      const remote = await save
      refreshPhoto(id)
      if (version !== localVersion.current || id !== liveId.current) return
      setLocalAdjust({
        face_light: Number(remote.local.face_light) || 0,
        subject: Number(remote.local.subject) || 0,
        background: Number(remote.local.background) || 0,
        skin: Number(remote.local.skin) || 0,
        enabled: remote.local.enabled !== false,
      })
      setPrediction(current => current && ({...current, local:remote.local}))
    } catch (err) {
      if (version !== localVersion.current || id !== liveId.current) return
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
      void loadPrediction(id).catch(() => {})
    } finally {
      if (version === localVersion.current) setSavingLocal(false)
    }
  }

  async function applyShootStyle() {
    setError(null)
    setStyleNote(null)
    try {
      const result = await api<{ edited_frames: number; applied_to: number }>(`/shoots/${shootId}/style-offset`, { method: "POST" })
      setStyleNote(
        result.applied_to > 0
          ? `Shifted ${result.applied_to} photos from ${result.edited_frames} edited.`
          : "Every photo in this shoot is already edited.",
      )
      if (activeId) {
        await loadPrediction(activeId)
        setRev((value) => value + 1)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function applyScene() {
    const exposure = prediction?.sliders.find((row) => row.name === "Exposure2012")
    if (!activeId || !exposure) return
    try {
      await api(`/shoots/${shootId}/overrides`, {
        method: "POST",
        body: JSON.stringify({ frame_id: activeId, slider: "Exposure2012", value: exposure.value, scope: "scene" }),
      })
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    }
  }

  async function applySelection() {
    if (!prediction || selected.length === 0) return
    setApplying(true)
    setApplyNote(null)
    let updated = 0
    let skipped = 0
    try {
      for (const id of selected) {
        const detail =
          id === activeId
            ? { prediction }
            : await api<Frame & { prediction: Prediction | null }>(`/frames/${id}`)
        const target = detail.prediction
        if (!target) {
          skipped += 1
          continue
        }
        for (const name of TONE) {
          const source = prediction.sliders.find((row) => row.name === name)
          const dest = target.sliders.find((row) => row.name === name)
          if (!source || !dest || dest.locked) continue
          const raw = applyMode === "absolute" ? source.value : dest.value + (source.value - source.predicted)
          const value = name === "Exposure2012" ? Math.round(raw * 100) / 100 : Math.round(raw)
          await api(`/shoots/${shootId}/overrides`, {
            method: "POST",
            body: JSON.stringify({ frame_id: id, slider: name, value, scope: "frame" }),
          })
        }
        updated += 1
      }
      if (activeId) await loadPrediction(activeId)
      setRev((value) => value + 1)
      setApplyNote(
        `${updated} photos updated. Crop, straighten, and masks were not included.${skipped ? ` ${skipped} had no edit yet.` : ""}`,
      )
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : copy["E-EDT-01"])
    } finally {
      setApplying(false)
    }
  }

  function onFrameClick(event: { metaKey: boolean; ctrlKey: boolean; shiftKey: boolean }, id: string, index: number) {
    if (event.metaKey || event.ctrlKey || event.shiftKey) setScope("selection")
    if (event.metaKey || event.ctrlKey) {
      setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]))
      return
    }
    if (event.shiftKey) {
      const anchorId = frameId || selected[0]
      const strip = queue
      const anchor = Math.max(0, strip.findIndex((frame) => frame.id === anchorId))
      const start = Math.min(anchor, index)
      const end = Math.max(anchor, index)
      setSelected(strip.slice(start, end + 1).map((frame) => frame.id))
      return
    }
    if(id===activeId && !batch) setSelected([id])
    else visit(id)
  }

  async function readSidecars() {
    setError(null)
    try {
      const result = await api<{ count: number }>(`/shoots/${shootId}/xmp/sync`, {
        method: "POST",
        body: JSON.stringify({ action: "read" }),
      })
      setNotice(result.count ? `Read ${result.count} Lightroom sidecar${result.count === 1 ? "" : "s"}.` : "No sidecar next to these raws.")
      if (activeId) await loadPrediction(activeId)
      setRev((value) => value + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read the sidecars.")
    }
  }

  async function exportStill(format: "jpeg" | "tiff") {
    if (!activeId) {
      setExported(null)
      setError(copy["EM-EDT-01"])
      return
    }
    setError(null)
    setNotice(null)
    try {
      const result = await api<{ files: string[]; skipped?: { error: string }[] }>(`/shoots/${shootId}/export`, {
        method: "POST",
        body: JSON.stringify({ format, frame_ids: [activeId] }),
      })
      const file = result.files?.[0]
      const skipped = result.skipped?.length ?? 0
      if (file) setExported(file)
      else setExported(null)
      if (!file) setError(copy["E-SYS-04"].replace("{N}", String(Math.max(skipped, 1))))
      else if (skipped > 0) setNotice(copy["E-SYS-04"].replace("{N}", String(skipped)))
    } catch (err) {
      setExported(null)
      setError(err instanceof Error ? err.message : copy["E-SYS-04"].replace("{N}", "1"))
    }
  }

  async function saveRetouch() {
    if (!activeId) return
    touch.setSaving(true)
    setError(null)
    try {
      const saved = await api<{ copy_photo_id: string }>(`/photos/${activeId}/retouch/save-copy`, {
        method: "POST",
        body: JSON.stringify({ recipe: touch.recipe, face: touch.face, format: "jpg" }),
      })
      await loadFrames()
      if (saved.copy_photo_id) navigate(`/shoots/${shootId}/edit/${saved.copy_photo_id}`)
      setNotice("Saved a retouched copy alongside the original.")
    } catch (err) {
      setError(err instanceof Error ? err.message : "The retouched copy did not save.")
    } finally {
      touch.setSaving(false)
    }
  }

  function toggleName(name: string, picked: string[], setPicked: (next: string[]) => void) {
    setPicked(picked.includes(name) ? picked.filter((item) => item !== name) : [...picked, name])
  }

  const changed = new Set(prediction?.sliders.filter(row =>
    GROUPS.some(([,names]) => names.includes(row.name)) && Math.abs(row.value - row.predicted) > 0.0001
  ).map(row => row.name))
  const clamped = (prediction?.sliders || []).filter((row) => row.clamped)
  const histogramSrc = activeId && view === "before" ? renderUrl(activeId, "before", rev) : afterSrc
  const chooserNames = namesOnFrame()
  const stripSource = (frame:Frame) => (prediction || rev > 0 ? renderUrl(frame.id, "after", renderRevision(frame.id)) : previewUrl(frame.id, "screen", rev))
  const selectedSet = new Set(selected)
  const exportIds = selected.length ? selected : activeId ? [activeId] : []
  const exportTarget = exportIds.length===1 ? frames?.find(frame=>frame.id===exportIds[0])?.filename : undefined

  useLayoutEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (document.querySelector('[role="dialog"]')) return
      if (event.metaKey || event.ctrlKey || event.altKey) return
      if (event.key === "Escape" && inspecting) {
        setCompareFaces(false)
        return
      }
      if (typingTarget(event.target)) return
      const current = frames?.[activeIndex]
      if(event.shiftKey && event.key.toLowerCase()==="r" && current && !event.isComposing) {
        event.preventDefault()
        if(!event.repeat) togglePin()
        return
      }
      const body = current && reviewKey(event,current)
      if (current && body && !(tool==="crop" && body.pick===-1)) {
        event.preventDefault()
        if (!event.repeat) flagCurrent(body)
        return
      }
      if (faceReady && event.key.toLowerCase()==="f") {
        event.preventDefault()
        if(!event.repeat) setCompareFaces(open=>!open)
        return
      }
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        event.preventDefault()
        if(inspecting) return stepFace(event.key==="ArrowRight" ? 1 : -1)
        const next = event.key === "ArrowRight" ? nextPhoto : priorPhoto
        if (next) visit(next.id)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  })

  return (
    <div className="relative flex h-full min-h-0 flex-col overflow-hidden">
      <div className="develop-layout flex min-h-0 flex-1 flex-col lg:flex-row">
      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-black">
        <div className="studio-editbar cinema-hide">
          <div className="studio-views" onClick={() => {setCompareFaces(false);if(tool==="touchup") setTool("adjust")}}>
            <button aria-pressed={!inspecting && tool!=="touchup" && view === "after"} data-testid="view-after" onClick={()=>setView("after")}>After</button>
            <button aria-pressed={!inspecting && tool!=="touchup" && view === "before"} data-testid="view-before" onClick={()=>setView("before")}>Before</button>
            <button aria-label="Split" title="Split" aria-pressed={!inspecting && tool!=="touchup" && view === "split"} data-testid="view-split" onClick={()=>setView("split")}><SquareSplitHorizontal/></button>
            <button aria-label="Side by side" title="Side by side" aria-pressed={!inspecting && tool!=="touchup" && view === "side"} data-testid="view-side" onClick={()=>setView("side")}><Columns2/></button>
          </div>
          {frames?.[activeIndex] && <EditReview pinned={reviewPinned} togglePin={togglePin} frame={frames[activeIndex]} count={selected.length}
            decision={decision} disabled={editing}/>}
          <div className="studio-actions">
            <button aria-label="Editing panel" aria-expanded={panelOpen} aria-controls="develop-inspector"
              title={panelOpen ? "Hide editing panel" : "Show editing panel"} onClick={() => setPanelOpen(!panelOpen)}>
              <PanelRight size={16}/>
            </button>
            <button aria-label="More edit actions" disabled={savingGrade} title="More edit actions" onClick={()=>setActionsOpen(true)}><Ellipsis size={18}/></button>
            <button aria-label="Proof sheet" title="Proof sheet" data-testid="open-proof" disabled={!frames?.length || savingGrade || editing} onClick={()=>setProofOpen(true)}><LayoutGrid size={15}/><span>Proof sheet</span></button>
          </div>
          {prediction && <Button size="sm" variant="primary" data-testid="open-export" title={exportTarget ? "Export "+exportTarget : "Export "+exportIds.length+" photos"}
            disabled={savingGrade || editing || !frames || !exportIds.length} onClick={()=>{setDelivery(exportIds);setExportOpen(true)}}><Download size={14}/>Export{selected.length>1 && <span className="export-size">{selected.length}</span>}</Button>}
        </div>
        {reviewFrame && <PhotoCritique key={reviewFrame} id={reviewFrame} close={() => setReviewFrame("")} />}
        <Modal open={actionsOpen} onOpenChange={setActionsOpen} title="Photo actions">
          <div className="tool-list" onClick={e=>{if ((e.target as Element).closest("button")) setActionsOpen(false)}}>
            <button data-testid="open-critique" disabled={!prediction || !activeId || editing || savingGrade}
              onClick={() => activeId && setReviewFrame(activeId)}>Photo critique · OpenAI BYOK</button>
            <button data-testid="open-copy" disabled={!prediction} onClick={openCopy}>Copy adjustments</button>
            <button data-testid="paste-edits" disabled={!prediction || syncing || savingGrade || editing || (source ? !sourceFrame || !destinations.length : !clip)} onClick={()=>void pasteEdits()}>
              {sourceFrame ? `Paste from ${sourceFrame.filename} · ${destinations.length} selected` : "Paste adjustments"}</button>
            <button data-testid="export-jpeg" disabled={!prediction} onClick={()=>void exportStill("jpeg")}>Quick export JPEG</button>
            <button data-testid="export-tiff" disabled={!prediction} onClick={()=>void exportStill("tiff")}>Quick export TIFF</button>
            <button data-testid="lightroom-review" disabled={!prediction || savingGrade || editing}
              onClick={()=>navigate(`/shoots/${shootId}/write`,{state:{selection:selected,activeId}})}>Review Lightroom sidecars…</button>
            <button data-testid="export-xmp" disabled={!prediction || savingGrade || editing} onClick={()=>void exportXmp()}>Quick stage XMP · All edited photos</button>
            <button data-testid="read-xmp" disabled={!frames?.length} onClick={()=>void readSidecars()}>Read XMP</button>
          </div>
          {prediction?.model_version && <p className="mt-4 text-xs" data-testid="model-version">{prediction.model_version}</p>}
        </Modal>
        {job && job.status === "running" && (
          <div className="mb-2">
            <JobProgress
              job={job}
              testId="edit-progress"
              onCancel={() => {
                void cancelJob(job.id).catch(() => undefined)
              }}
            />
          </div>
        )}
        {error && (
          <p className="mb-2 text-[13px] text-[var(--bad)]" role="alert" data-testid="edit-error">
            {error}
          </p>
        )}
        {notice && (
          <p className="edit-feedback" role="status" data-testid="edit-notice">
            {notice}
          </p>
        )}
        {exported && !exportOpen && (
          <p className="truncate px-4 py-1 text-xs text-[var(--good)]" title={exported} data-testid="export-result">
            Exported {exported}
          </p>
        )}
        {filtered && frames && position<0 && <div className="strip-outside" role="status">
          This photo no longer matches the filter. <button onClick={showShoot}>Show entire shoot</button>
        </div>}
        {frames === null && !error && (
          <p className="mb-2 text-[12px] text-[var(--muted)]" data-testid="edit-loading">
            Loading this shoot…
          </p>
        )}
        {frames !== null && frames.length === 0 && !error && (
          <p data-testid="edit-no-frames">This shoot has no photos to edit.</p>
        )}
        {frames !== null && frames.length > 0 && !prediction && activeId && (
          <div className="relative min-h-0 flex-1">
            <FitPhoto src={previewUrl(activeId, "full")} alt="Preview" testId="edit-preview" className="absolute inset-0" />
            <div className="absolute left-3 top-3 z-10 max-w-sm rounded-lg border border-[var(--line)] bg-black/80 px-3 py-2">
              <p data-testid="edit-empty">{copy["EM-EDT-01"]}</p>
              <label className="mt-2 block text-[12px] text-[var(--muted)]">
                Exposure
                <input
                  data-testid="before-exposure"
                  className="mt-1 w-full"
                  type="range"
                  min={-1}
                  max={2}
                  step={0.05}
                  defaultValue={0.4}
                  onChange={(event) => void setBefore(Number(event.target.value))}
                />
              </label>
            </div>
          </div>
        )}
        <div
          className="photo-stage relative min-h-0 flex-1 overflow-hidden" hidden={!prediction} style={!prediction ? {display:"none"} : undefined}
          data-photo-stage=""
          data-testid="edit-stage"
        >
        {inspecting && activeId && <FaceCompare key={"faces-"+activeId} id={activeId} rev={renderRevision(activeId)} boxes={faceBoxes} index={faceIndex} move={stepFace} close={()=>setCompareFaces(false)} />}
        {tool === "touchup" && activeId && <TouchUpStage photoId={activeId} state={touch} />}
        {prediction && activeId && tool !== "touchup" && (
          <DevelopCanvas key={activeId} hidden={inspecting}
            subject={faceReady && faceBoxes.length===1 ? faceBoxes[0] : undefined} frame={activeId} before={renderUrl(activeId,"before",rev)}
            after={afterSrc} mode={view} scale={scale} onScale={setScale} peek={peekBefore}
            geometry={stageTool==="adjust" ? undefined : <StageImage
              src={afterSrc} alt="After" testId="after-image" frameClassName="absolute inset-0"
              tool={stageTool} recipe={recipe} healSize={healSize} healFeather={healFeather}
              straightenDrag={straightenDrag} onCommit={commitGeometry} onError={()=>setError(copy["E-EDT-01"])}
            />}/>
        )}
        </div>
      </section>
      <aside ref={inspector} id="develop-inspector" hidden={!panelOpen} className="studio-inspector cinema-hide max-h-[42vh] overflow-auto border-t border-[var(--line)] p-3 lg:max-h-none lg:w-[332px] lg:shrink-0 lg:border-l lg:border-t-0" data-testid="edit-panel">
        {prediction && activeId && <Histogram src={histogramSrc} />}
        <div className="studio-tools" aria-label="Editing tools">
          {([
            ["adjust","Adjust",SlidersHorizontal],["crop","Crop",Crop],["heal","Heal",Bandage],
            ["touchup","Portrait",ScanFace],["curves","Curves",ChartSpline],["color","Color",Palette],
          ] as const).map(([id,label,Icon])=><button key={id} data-testid={id+"-tool"} aria-pressed={tool===id}
            disabled={!activeId || (!prediction && id !== "adjust" && id !== "touchup")}
            onClick={()=>{inspector.current?.scrollTo(0,0);setCompareFaces(false); setTool(id); if(view==="before" || id==="crop" || id==="heal") setView("after")}}>
            <Icon size={17} strokeWidth={1.6}/>{label}
          </button>)}
        </div>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          {tool==="adjust" && prediction ? <button className="look-jump" title="Go to AI look and batch settings"
            onClick={()=>stylePanel.current?.scrollIntoView({block:"start"})}>
            <Sparkles size={14}/>AI look<ChevronDown size={13}/>
          </button> : (<h2 className="text-[13px] font-medium">{tool === "crop" ? "Crop & straighten" : tool === "heal" ? "Spot heal" : tool === "touchup" ? "Portrait Touch-Up" : tool === "curves" ? "Tone Curve" : tool === "color" ? "Color Grading" : "Adjustments"}</h2>)}
          {activeId && prediction && tool === "adjust" && (
            <div className="flex gap-3">
              <button className="text-[12px] text-[var(--muted)]" disabled={savingGrade} data-testid="reset-ai" onClick={() => void resetAi()}>
                Reset to AI
              </button>
              <button className="text-[12px] text-[var(--muted)]" disabled={savingGrade} title="Reset to original" aria-label="Reset to original" data-testid="reset-raw" onClick={() => void resetRaw()}>
                Reset original
              </button>
            </div>
          )}
        </div>
        {tool === "touchup" && <TouchUpPanel state={touch} onSave={() => void saveRetouch()} />}
        {tool === "curves" && activeId && prediction && (
          <ToneCurveEditor
            frameId={activeId}
            onChanged={() => {
              setRev((value) => value + 1)
            }}
          />
        )}
        {tool === "color" && activeId && (
          <ColorGradingPanel onSaving={setSavingGrade} key={activeId} onSaved={() => setRev(value => value + 1)} onError={setError} shootId={shootId} photoId={activeId} onPreview={setColorSrc} />
        )}
        {prediction && (tool === "crop" || tool === "heal") && (
          <GeometryPanel
            mode={tool}
            recipe={recipe}
            healSize={healSize}
            healFeather={healFeather}
            onHealSize={setHealSize}
            onHealFeather={setHealFeather}
            onCommit={commitGeometry}
            onDragging={setStraightenDrag}
            onAutoStraighten={() => void autoStraighten()}
            onSmartCrop={() => void smartCrop()}
            onResetCrop={() => commitGeometry(emptyRecipe())}
            onUndoHeal={() => {
              const prev = healPast.current.pop()
              const next = { ...recipe, spots: prev ?? recipe.spots.slice(0, -1) }
              commitGeometry(next, false)
            }}
          />
        )}
        {tool === "adjust" && prediction && <div className="adjustment-groups">
          <div className="adjustment-toolbar">
            <button type="button" aria-pressed={modifiedOnly} onClick={() => setModifiedOnly(!modifiedOnly)}
              title="Show only adjustments that differ from AI">Changed <span>{changed.size}</span></button>
            <span role="status">{pendingWrites > 0 ? "Saving…" : ""}</span>
            <button aria-label="Recent adjustments" title="Recent adjustments for this photo" aria-expanded={showSteps}
              aria-controls="recent-adjustments" onClick={() => setShowSteps(open => !open)}><History size={15}/></button>
            <button aria-label="Undo adjustment" title={adjustmentTitle("Undo", previous)} disabled={editing || savingGrade || !previous} onClick={() => void undoEdit()}><Undo2 size={15}/></button>
            <button aria-label="Redo adjustment" title={adjustmentTitle("Redo", nextStep)} disabled={editing || savingGrade || !nextStep} onClick={() => void redoEdit()}><Redo2 size={15}/></button>
          </div>
          <section id="recent-adjustments" hidden={!showSteps} aria-label="Recent slider changes" className="slider-steps">
            <header>Recent adjustments <span>This photo</span></header>
            {!previous ? <p>{nextStep ? "All steps undone. Redo to bring them back." : "Slider changes appear here as you edit."}</p> :
              <div key={activeId}>
                {showSteps && steps?.past.slice().reverse().map(({before, after}, index) => {
                  const label = LABELS[before.name] || before.name
                  const row = prediction.sliders.find(r => r.name === before.name)
                  const same = before.value === null ? row?.override == null && row?.value === row?.predicted : row?.value === before.value
                  const title = "Restore " + label + " to " + adjustmentValue(before) + " on this photo"
                  return <button key={index} title={title} aria-label={title}
                    disabled={!row || row.locked || same || editing || savingGrade}
                    onClick={() => void saveSlider(before, "restore")}>
                    <span>{label}</span><span>{adjustmentValue(before)} → {adjustmentValue(after)}</span><RotateCcw size={12}/>
                  </button>
                })}
              </div>}
            {previous && <p>Choose a step to restore its previous value.</p>}
          </section>
          {modifiedOnly && !changed.size && <button className="adjustment-empty" onClick={() => setModifiedOnly(false)}>No changes · Show all sliders</button>}
          {GROUPS.map(([title, names]) => {
            const rows = names.map(name => prediction.sliders.find(row => row.name === name))
              .filter((row): row is SliderRow => !!row && (!modifiedOnly || changed.has(row.name)))
            if (!rows.length) return null
            const closed = collapsed.includes(title)
            const count = rows.filter(row => changed.has(row.name)).length
            return (
              <section key={title}>
                <button className="adjustment-section" aria-expanded={!closed}
                  onClick={() => setCollapsed(closed ? collapsed.filter(key => key !== title) : [...collapsed, title])}>
                  {title}{count > 0 && <span>{count}</span>}<ChevronDown size={14}/>
                </button>
                <div hidden={closed}>
                  {rows.map(row => (
                    <SliderField key={activeId + row.name} row={row} onCommit={value => saveSlider({name:row.name, value})} />
                  ))}
                </div>
              </section>
            )
          })}
        </div>}
        {tool === "adjust" && (
          <div ref={stylePanel} className="look-settings mb-4 space-y-3" data-testid="develop-tools">
            <h3><Sparkles size={14}/>AI look</h3>
            <div className="flex items-end gap-2">
            {looks.length > 0 && (
              <button type="button" data-testid="starter-preset" disabled={editing} aria-haspopup="dialog" onClick={()=>setLooksOpen(true)}
                className="studio-input flex min-w-0 flex-1 items-center justify-between gap-2">
                <span className="truncate">{looks.find(item=>item.id===lookId)?.display_name || lookId}</span>
                <LayoutGrid size={14} className="shrink-0 text-[var(--muted)]"/>
              </button>
            )}
            <Modal open={looksOpen} onOpenChange={setLooksOpen} title="Choose a look" xl
              footer={<div className="flex items-center justify-between gap-3">
                <span className="text-xs text-[var(--muted)]">Base previews · AI adjusts each photo when you run the edit.</span>
                <Button onClick={()=>setLooksOpen(false)}>Cancel</Button>
              </div>}>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                {looks.map(look=><button key={look.id} aria-pressed={look.id===lookId} className="look-option"
                  onClick={()=>{setPendingLook(look.id+"@"+look.version);setLooksOpen(false)}}>
                  {activeId && <PhotoThumb className="look-cover" src={`/engine/frames/${activeId}/looks/${look.id}?v=${look.version}`}/>}
                  <span>{look.display_name || look.name}</span>
                </button>)}
              </div>
            </Modal>
            </div>
            <div className="flex items-center gap-2">
              <select aria-label="AI edit scope" className="studio-input min-w-0 flex-1" value={scope}
                disabled={editing} onChange={e => setScope(e.target.value)}>
                {filtered && <option value="review">{batch ? "Original selection" : "Filtered"} ({queue.length})</option>}
                <option value="shoot">Entire shoot ({frames?.length ?? 0})</option>
                <option value="photo">This photo</option>
                <option value="picks" disabled={!picks.length}>Picks ({picks.length})</option>
                <option value="selection" disabled={!selected.length}>Selection ({selected.length})</option>
              </select>
              <Button size="sm" data-testid="run-edit" disabled={!activeId || editing || !editCount || savingGrade}
                variant={prediction ? "outline" : "primary"} onClick={()=>void runEdit()}>
                <Sparkles size={14}/>{editing ? "Editing…" : `AI edit ${editCount}`}
              </Button>
            </div>
            {prediction && <label className="block text-[12px] tracking-normal text-[var(--muted)]">
              <span className="flex items-baseline justify-between gap-2">
                <span>Style Intensity</span>
                <span className="num text-[var(--ink)]">{styleIntensity}%</span>
              </span>
              <input
                data-testid="style-intensity"
                className="mt-1 w-full"
                type="range"
                min={0}
                max={150}
                step={1}
                value={styleIntensity}
                onChange={(event) => setStyleIntensity(Number(event.target.value))}
                onKeyUp={event => { if (event.key.startsWith("Arrow")) void applyStyleIntensity(Number(event.currentTarget.value)) }}
                onPointerUp={(event) => void applyStyleIntensity(Number((event.target as HTMLInputElement).value))}
              />
            </label>}
            {prediction && faceBoxes.length > 0 && <section className="face-light" aria-busy={savingLocal} aria-label="Face Light">
              <div>
                <label htmlFor="face-strength"><ScanFace size={16}/>Face Light</label>
                {faceReady && <button type="button" data-testid="inspect-faces" aria-pressed={inspecting}
                  onClick={()=>setCompareFaces(open=>!open)}>
                  {inspecting ? "Full photo" : faceBoxes.length === 1 ? "Compare face" : `Compare ${faceBoxes.length} faces`}
                </button>}
                <output className="num" htmlFor="face-strength">{Math.round((localAdjust.face_light ?? 0)*100)}%</output>
              </div>
              <input id="face-strength" type="range" min={0} max={100} step={1} data-testid="local-face-light"
                value={Math.round((localAdjust.face_light ?? 0)*100)}
                onChange={e=>setLocalAdjust({...localAdjust,face_light:Number(e.currentTarget.value)/100})}
                onPointerUp={e=>void applyLocalAdjust({...localAdjust,face_light:Number(e.currentTarget.value)/100})}
                onKeyUp={e=>{if (/^(Arrow|Home|End|Page)/.test(e.key)) void applyLocalAdjust({...localAdjust,face_light:Number(e.currentTarget.value)/100})}}/>
            </section>}
            {prediction && <details className="studio-disclosure"><summary>Smart tools & local adjustments</summary>
            <div className="flex flex-wrap gap-1.5">
              <Button size="sm" data-testid="auto-straighten" onClick={() => void autoStraighten()}>
                Auto-Straighten
              </Button>
              <Button size="sm" data-testid="smart-crop" onClick={() => void smartCrop()}>
                Smart Crop
              </Button>
              <Button size="sm" data-testid="match-look" onClick={() => void matchLook()}>
                Match Look
              </Button>
            </div>
            <div className="space-y-2 border-t border-[var(--line)] pt-3" data-testid="local-adjust">
              <h3 className="text-[11px] tracking-normal text-[var(--faint)]">Local Adjustments</h3>
              {(
                [
                  ["subject", "Subject Lift", "local-subject"],
                  ["background", "Background Darken", "local-background"],
                  ["skin", "Skin Warmth / Smooth", "local-skin"],
                ] as const
              ).map(([key, label, testId]) => (
                <label key={key} className="block text-[12px] tracking-normal text-[var(--muted)]">
                  <span className="flex items-baseline justify-between gap-2">
                    <span>{label}</span>
                    <span className="num text-[var(--ink)]">{Math.round(localAdjust[key] * 100)}</span>
                  </span>
                  <input
                    data-testid={testId}
                    className="mt-1 w-full"
                    type="range"
                    min={0}
                    max={100}
                    step={1}
                    value={Math.round(localAdjust[key] * 100)}
                    onChange={(event) => setLocalAdjust((current) => ({ ...current, [key]: Number(event.target.value) / 100 }))}
                    onKeyUp={(event) => {
                      if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(event.key)) {
                        void applyLocalAdjust({ ...localAdjust, [key]: Number(event.currentTarget.value) / 100 })
                      }
                    }}
                    onPointerUp={(event) =>
                      void applyLocalAdjust({
                        ...localAdjust,
                        [key]: Number((event.target as HTMLInputElement).value) / 100,
                      })
                    }
                  />
                </label>
              ))}
            </div></details>}
          </div>
        )}
        {tool === "adjust" && prediction && <details className="studio-disclosure"><summary>Sync & apply edits</summary>
          {clamped.length>0 && <p className="text-xs text-[var(--warn)]">{clamped.length} adjustments at their limits</p>}
        {prediction?.guardrails?.includes("denoise-suggested") && (
          <p className="mt-3 text-[12px] text-[var(--warn)]" title="High ISO. Run Denoise in Lightroom.">
            Denoise suggested
          </p>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button size="sm" data-testid="open-sync" disabled={selected.length < 2} onClick={() => openSelective("sync")}>
            Sync…
          </Button>
          <label className="flex items-center gap-1.5 text-[12px] text-[var(--muted)]">
            <input
              data-testid="auto-sync"
              type="checkbox"
              checked={autoSync}
              disabled={selected.length < 2}
              onChange={(event) => setAutoSync(event.target.checked)}
            />
            Auto-sync
          </label>
          <Button size="sm" data-testid="match-scene" disabled={!prediction || syncing} onClick={() => void matchScene()}>
            Match scene exposure
          </Button>
          <Button size="sm" data-testid="sync-burst" disabled={!prediction || syncing} onClick={() => void syncBurst()}>
            Sync to burst
          </Button>
          <Button size="sm" disabled={!activeId || !prediction} onClick={() => void applyScene()}>
            Apply to scene
          </Button>
          <Button size="sm" data-testid="open-apply" disabled={selected.length === 0} onClick={() => setApplyOpen(true)}>
            Apply to selection
          </Button>
          <Button size="sm" data-testid="style-offset" disabled={!prediction} onClick={() => void applyShootStyle()}>
            Use edits in this shoot
          </Button>
        </div>
        {styleNote && (
          <p className="mt-2 text-[12px] text-[var(--muted)]" data-testid="style-offset-note">
            {styleNote}
          </p>
        )}
        </details>}
        <details className="studio-disclosure"><summary data-testid="history-toggle"><History size={14}/> History & snapshots</summary>
        {activeId && (
          <SnapshotsPanel
            shootId={shootId}
            frameId={activeId}
            onRestored={() => {
              void loadFrames()
              setRev((value) => value + 1)
            }}
          />
        )}
        </details>
      </aside>
      <Modal open={applyOpen} onOpenChange={setApplyOpen} title="Apply to selection" testId="apply-sheet">
        <p data-testid="apply-count">{selected.length} {selected.length === 1 ? "photo" : "photos"} selected.</p>
        <h3 className="mt-4 text-[12px] font-medium text-[var(--ink)]">Settings to apply</h3>
        <ul className="mt-2 space-y-1 text-[13px]">
          <li className="flex justify-between gap-3"><span>Tone (Exposure to Blacks)</span><span className="text-[var(--accent-tint)]">Included</span></li>
          <li className="flex justify-between gap-3"><span>Crop and straighten</span><span>Not included</span></li>
          <li className="flex justify-between gap-3"><span>Mask references</span><span>Not included</span></li>
        </ul>
        <h3 className="mt-4 text-[12px] font-medium text-[var(--ink)]">How to apply</h3>
        <div className="mt-2 flex gap-2">
          {(["absolute", "delta"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              className={`rounded-lg px-3 py-1 ${applyMode === mode ? "bg-[var(--hover)] text-[var(--ink)]" : "text-[var(--faint)]"}`}
              onClick={() => setApplyMode(mode)}
            >
              {mode === "absolute" ? "Absolute value" : "Change by amount"}
            </button>
          ))}
        </div>
        <p className="mt-3">
          {applyMode === "absolute"
            ? "Each selected photo gets this frame’s Exposure through Blacks."
            : "Each selected photo moves by the difference between this frame’s value and its prediction."}
          {" "}Frames you did not select stay as they are. This does not re-run the edit head.
        </p>
        {!prediction && <p className="mt-2">Run edit first. Tone values come from this frame.</p>}
        {applyNote && <p className="mt-2 text-[var(--ink)]" data-testid="apply-note">{applyNote}</p>}
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={() => setApplyOpen(false)}>Cancel</Button>
          <Button variant="primary" data-testid="apply-confirm" disabled={!prediction || applying} onClick={() => void applySelection()}>
            {applying ? "Applying…" : "Apply"}
          </Button>
        </div>
      </Modal>
      <Modal open={copyOpen} onOpenChange={setCopyOpen} title="Copy adjustments" testId="copy-sheet">
        <p>Copy the current values. Paste applies this snapshot, even if you move a slider afterward.</p>
        <ul className="mt-3 space-y-1.5">
          {COPY_GROUPS.map((group) => (
            <li key={group.id}>
              <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
                <input
                  data-testid={`copy-group-${group.id}`}
                  type="checkbox"
                  checked={group.names.filter((name) => chooserNames.includes(name)).every((name) => copyPicked.includes(name)) && group.names.some((name) => chooserNames.includes(name))}
                  onChange={() => {
                    const names = group.names.filter((name) => chooserNames.includes(name))
                    const allOn = names.every((name) => copyPicked.includes(name))
                    setCopyPicked(allOn ? copyPicked.filter((name) => !names.includes(name)) : [...new Set([...copyPicked, ...names])])
                  }}
                />
                {group.label}
              </label>
            </li>
          ))}
          <li>
            <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
              <input data-testid="copy-group-crop" type="checkbox" checked={copyCrop} onChange={(event) => setCopyCrop(event.target.checked)} />
              Crop/Straighten
            </label>
          </li>
          <li>
            <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
              <input data-testid="copy-group-touchup" type="checkbox" checked={copyTouch} onChange={(event) => setCopyTouch(event.target.checked)} />
              Touch-Up
            </label>
          </li>
        </ul>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" data-testid="copy-all" onClick={() => setCopyPicked(chooserNames)}>All</Button>
          <Button size="sm" data-testid="copy-tone" onClick={() => setCopyPicked(TONE.filter((name) => chooserNames.includes(name)))}>Tone</Button>
          <Button size="sm" data-testid="copy-presence" onClick={() => setCopyPicked(PRESENCE.filter((name) => chooserNames.includes(name)))}>Presence</Button>
          <Button size="sm" data-testid="copy-wb" onClick={() => setCopyPicked(WHITE_BALANCE.filter((name) => chooserNames.includes(name)))}>White balance</Button>
        </div>
        <ul className="mt-3 grid grid-cols-2 gap-2">
          {chooserNames.map((name) => (
            <li key={name}>
              <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
                <input data-testid={`copy-${name}`} type="checkbox" checked={copyPicked.includes(name)} onChange={() => toggleName(name, copyPicked, setCopyPicked)} />
                {LABELS[name] || name}
              </label>
            </li>
          ))}
        </ul>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={() => setCopyOpen(false)}>Cancel</Button>
          <Button variant="primary" data-testid="copy-confirm" onClick={confirmCopy}>Copy</Button>
        </div>
      </Modal>
      <Modal open={syncOpen} onOpenChange={setSyncOpen} title="Sync selection" testId="sync-sheet">
        <p>
          {selected.length} photos. Values come from the open photo when it is selected, otherwise the first selected photo.
          Locked sliders stay put. Sidecars are staged for the photos that change.
        </p>
        <ul className="mt-3 space-y-1.5">
          {COPY_GROUPS.map((group) => (
            <li key={group.id}>
              <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
                <input
                  data-testid={`sync-group-${group.id}`}
                  type="checkbox"
                  checked={group.names.filter((name) => chooserNames.includes(name)).every((name) => syncPicked.includes(name)) && group.names.some((name) => chooserNames.includes(name))}
                  onChange={() => {
                    const names = group.names.filter((name) => chooserNames.includes(name))
                    const allOn = names.every((name) => syncPicked.includes(name))
                    setSyncPicked(allOn ? syncPicked.filter((name) => !names.includes(name)) : [...new Set([...syncPicked, ...names])])
                  }}
                />
                {group.label}
              </label>
            </li>
          ))}
          <li>
            <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
              <input data-testid="sync-group-crop" type="checkbox" checked={syncCrop} onChange={(event) => setSyncCrop(event.target.checked)} />
              Crop/Straighten
            </label>
          </li>
          <li>
            <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
              <input data-testid="sync-group-touchup" type="checkbox" checked={syncTouch} onChange={(event) => setSyncTouch(event.target.checked)} />
              Touch-Up
            </label>
          </li>
        </ul>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" data-testid="sync-all" onClick={() => setSyncPicked(chooserNames)}>All</Button>
          <Button size="sm" data-testid="sync-tone" onClick={() => setSyncPicked(TONE.filter((name) => chooserNames.includes(name)))}>Tone</Button>
          <Button size="sm" data-testid="sync-presence" onClick={() => setSyncPicked(PRESENCE.filter((name) => chooserNames.includes(name)))}>Presence</Button>
          <Button size="sm" data-testid="sync-wb" onClick={() => setSyncPicked(WHITE_BALANCE.filter((name) => chooserNames.includes(name)))}>White balance</Button>
        </div>
        <ul className="mt-3 grid grid-cols-2 gap-2">
          {chooserNames.map((name) => (
            <li key={name}>
              <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
                <input data-testid={`sync-${name}`} type="checkbox" checked={syncPicked.includes(name)} onChange={() => toggleName(name, syncPicked, setSyncPicked)} />
                {LABELS[name] || name}
              </label>
            </li>
          ))}
        </ul>
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button data-testid="sync-match-scene" disabled={syncing} onClick={() => void matchScene()}>Match scene exposure</Button>
          <Button data-testid="sync-to-burst" disabled={syncing} onClick={() => void syncBurst(syncPicked)}>Sync to burst</Button>
          <Button onClick={() => setSyncOpen(false)}>Cancel</Button>
          <Button variant="primary" data-testid="sync-confirm" disabled={syncing || syncPicked.length === 0} onClick={() => void confirmSync()}>
            {syncing ? "Syncing…" : "Sync"}
          </Button>
        </div>
      </Modal>
      <SelectiveSyncModal
        open={selectiveOpen}
        mode={selectiveMode}
        selectedCount={selected.length}
        sourceName={frames?.find(f=>f.id===(selectiveMode==="copy" ? activeId : primaryId))?.filename}
        groups={selectiveGroups}
        busy={syncing || savingGrade || editing}
        onOpenChange={open=>{if(!syncing) setSelectiveOpen(open)}}
        onGroups={setSelectiveGroups}
        onConfirm={() => void confirmSelective()}
      />
      {proofOpen && !!frames?.length && <ProofSheet draft={proofDraft} saveDraft={saveProofDraft} shootId={shootId} scope={filtered ? queue : undefined} explicit={!!batch || scope==="selection"} rev={rev + Object.values(localRevisions).reduce((sum, n) => sum + n, 0)} selected={selected}
        sidecars={ids=>navigate(`/shoots/${shootId}/write`,{state:{selection:ids,activeId}})}
        close={() => setProofOpen(false)}
        edit={id => {
          setProofOpen(false)
          setPanelOpen(true)
          if (!batch) setSelected([id])
          setTool("adjust")
          setScope("photo")
          navigate(`/shoots/${shootId}/edit/${id}`,{state:{review}})
        }}
        deliver={ids => {
          setProofOpen(false)
          setDelivery(ids)
          setExportOpen(true)
        }}
      />}
      {exportOpen && <ExportDialog
        open={exportOpen}
        shootId={shootId}
        frameIds={delivery}
        frames={frames ?? []}
        onOpenChange={setExportOpen}
        onExported={(file, skipped) => {
          setError(null)
          setExported(file)
          if (skipped > 0) setNotice(copy["E-SYS-04"].replace("{N}", String(skipped)))
        }}
        onError={(message) => {
          setExported(null)
          setError(message)
        }}
      />}
      </div>
      <div className="loupe-decisions">
        {decision.feedback}
        {reviewPinned && frames?.[activeIndex] && <ReviewDock frame={frames[activeIndex]} decision={decision}
          flag={flagCurrent} auto={advanceReview} toggleAuto={()=>setAdvanceReview(value=>!value)}
          unpin={togglePin} disabled={editing}/>}
      </div>
      {(frames ?? []).length > 0 && activeId && (
        <div className="edit-strip cinema-hide">
          {sourceFrame && <div className="paste-bar" title={"Current settings from "+sourceFrame.filename}>
            <button disabled={!prediction || !destinations.length || savingGrade || editing} onClick={()=>void pasteEdits()}
              data-testid="quick-paste">Paste to {destinations.length || "…"}</button>
            <button aria-label="Clear copied settings" onClick={()=>setSource(undefined)}>×</button>
          </div>}
          <div className="strip-nav">
            {filtered ? <button className="strip-filter" onClick={showShoot} aria-label="Show entire shoot" title={batch ? "Clear selection and show entire shoot" : refinement ? refinement+" · Show entire shoot" : "Show entire shoot"}><span>{batch ? "Selection" : refinement || "Filtered"}</span> ×</button>
              : <span>Photos</span>}
            <div>
              <button aria-label="Previous photo" disabled={!priorPhoto} onClick={()=>visit(priorPhoto.id)}><ChevronLeft/></button>
              <PhotoJump frames={queue} position={position} visit={visit} srcFor={stripSource}/>
              <button aria-label="Next photo" disabled={!nextPhoto} onClick={()=>visit(nextPhoto.id)}><ChevronRight/></button>
            </div>
          </div>
        <Filmstrip
          frames={queue}
          activeId={activeId}
          selected={selectedSet}
          editFrames
          srcFor={stripSource}
          onOpen={(id, index, event) => onFrameClick(event, id, index)}
          onMeta={id=>{setScope("selection");setSelected(current=>current.includes(id) ? current.filter(item=>item!==id) : [...current,id])}}
        />
        {faceReady && <button className="face-jump" data-testid="face-jump" aria-pressed={inspecting}
          aria-label="Compare detected faces" title="Compare faces (F) · Left and right move between faces"
          onClick={()=>setCompareFaces(open=>!open)}><ScanFace size={16}/>{faceBoxes.length}</button>}
        {canZoom && prediction && <div className="inspection-zoom" role="group" aria-label="Preview zoom">
          {([0,1,2] as const).map(level=><button key={level} aria-pressed={scale===level}
            data-testid={"zoom-preview-"+level} title={level ? level*100+"% of rendered preview" : "Fit to window (Z)"}
            onClick={()=>setScale(level)}>{level ? level*100+"%" : "Fit"}</button>)}
          <select aria-label="Preview scale" value={scale} onChange={event=>setScale(Number(event.target.value) as Inspection["scale"])}>
            <option value={0}>Fit</option><option value={1}>100%</option><option value={2}>200%</option>
          </select>
        </div>}
        </div>
      )}
    </div>
  )
}

// Numeric entry can go outside the suggested style band, within the engine's
// legal limits. Dragging keeps the finer scale of the current style.
function SliderField({row, onCommit}: {row: SliderRow; onCommit: (value: number | null) => Promise<void>}) {
  const [preview, setPreview] = useState<number>()
  const [draft, setDraft] = useState<string>()
  const sequence = useRef(0)
  const cancel = useRef(false)
  const label = LABELS[row.name] || row.name
  const value = preview ?? row.value
  const exposure = row.name === "Exposure2012"
  const temp = row.name === "Temperature"
  const [low, high] = exposure ? [-5, 5] : temp ? [2000, 50000] : row.name === "Tint" ? [-150, 150] : [-100, 100]
  const min = Math.min(row.band_lo, row.value)
  const max = Math.max(row.band_hi, row.value)
  const step = exposure ? 0.01 : temp ? 10 : 1
  const digits = exposure ? 2 : 0
  const display = (n: number) => formatSlider(row.name, Number(n.toFixed(digits)))
  const raw = String(Number(value.toFixed(digits)))
  const delta = value - row.predicted
  const text = draft?.trim().replace("−", "-").replace(/\s*(?:EV|K)$/i, "") ?? ""
  const normalized = temp && /^\d{1,2},\d{3}$/.test(text) ? text.replace(",", "") : text.replace(",", ".")
  const parsed = /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(normalized) ? Number(normalized) : NaN
  const invalid = draft !== undefined && (!draft.trim() || !Number.isFinite(parsed) || parsed < low || parsed > high)
  const marker = 100 * Math.max(0, Math.min(1, (row.predicted - min) / (max - min || 1)))

  function save(next: number | null) {
    const token = ++sequence.current
    setPreview(next ?? row.predicted)
    void onCommit(next).finally(() => {
      if (sequence.current === token) setPreview(undefined)
    })
  }

  return (
    <div className="studio-slider" data-changed={Math.abs(delta) > 0.0001} data-slider={row.name}>
      <span className="flex items-center justify-between gap-2">
        <span title={row.locked ? copy["T-LOCK-01"] : "Double-click to reset to AI"}
          onDoubleClick={() => { if (!row.locked) save(null) }}>
          {label}{row.locked ? " · Locked" : ""}
        </span>
        <span className="flex items-center gap-1">
          <input className="adjustment-value num" type="text" inputMode="decimal"
            aria-label={label + " value"} aria-invalid={invalid} disabled={row.locked}
            title={`Enter a value from ${low} to ${high}`}
            value={draft ?? display(value)}
            onFocus={event => {
              cancel.current = false
              setDraft(raw)
              const input = event.currentTarget
              requestAnimationFrame(() => { if (document.activeElement === input) input.select() })
            }}
            onChange={event => setDraft(event.target.value)}
            onKeyDown={event => {
              if (event.nativeEvent.isComposing) return
              if (event.key === "Escape" || event.key === "Enter") {
                event.preventDefault()
                event.stopPropagation()
                if (event.key === "Enter" && invalid) return
                cancel.current = event.key === "Escape"
                event.currentTarget.blur()
              }
              if (event.key === "ArrowUp" || event.key === "ArrowDown") {
                event.preventDefault()
                const increment = (event.shiftKey ? 10 : 1) * step * (event.key === "ArrowUp" ? 1 : -1)
                setDraft(String(Number(Math.max(low, Math.min(high, (invalid ? value : parsed) + increment)).toFixed(digits))))
              }
            }}
            onBlur={() => {
              if (!cancel.current && draft !== undefined && !invalid && parsed !== Number(raw)) save(Number(parsed.toFixed(digits)))
              setDraft(undefined)
            }}
          />
          <button type="button" title={`Reset to AI · ${display(row.predicted)}`}
            aria-label={`Reset ${label} to AI`} data-testid={`reset-${row.name}`}
            disabled={row.locked} onClick={() => save(null)}>
            <RotateCcw size={13} />
          </button>
        </span>
      </span>
      <Slider.Root className="relative flex items-center touch-none"
        min={min} max={max} step={step} value={[value]} disabled={row.locked || min === max}
        data-testid={exposure ? "exposure-slider" : undefined}
        onValueChange={next => setPreview(next[0])}
        onValueCommit={next => save(next[0])}
        onPointerCancel={() => setPreview(undefined)}>
        <Slider.Track className="relative h-1 flex-1 rounded bg-[var(--line)]">
          <Slider.Range className="absolute h-full rounded bg-[var(--accent)]" />
          {Math.abs(delta) > 0.0001 && <i className="ai-position" style={{left:`${marker}%`}}/>}
        </Slider.Track>
        <Slider.Thumb className="slider-thumb" aria-valuetext={display(value)} aria-label={label} />
      </Slider.Root>
      <span className="justify-between gap-2" data-testid={`delta-${row.name}`}>
        {invalid ? <span role="alert">Enter a number from {low} to {high}</span> :
          <><span>AI {display(row.predicted)}</span><span>{formatDelta(row.name, delta)}</span></>}
      </span>
    </div>
  )
}
