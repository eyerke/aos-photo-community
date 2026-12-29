import {beginCheck, checkPhoto, checkRest, currentCheck, type SpotCheck} from "../edit/spotCheck.ts"
import {SpotCheckBar} from "../edit/SpotCheckBar.tsx"
import {clearWarnings,toggleWarnings} from "../edit/meter.ts"
import {createLivePreview, type LivePreview} from "../edit/livePreview.ts"
import {FinishCopy} from "../edit/FinishCopy.tsx"
import { flushSync } from "react-dom"
import { usePhotoInspector, useWorkspaceView } from "../lib/photoWorkspace.ts"
import { PhotoJump } from "../cull/PhotoJump.tsx"
import {EditReview, ReviewDock} from "../cull/PhotoDecision.tsx"
import {reviewKey, usePhotoDecision, useAutoAdvance, type Decision} from "../cull/usePhotoDecision.tsx"
import { FitPhoto } from "../components/FitPhoto.tsx"
import {filterSummary,groupIndex,matchingFrames,useReviewState} from "../cull/review.ts"
import { PanelDivider } from "../components/PanelDivider.tsx"
import { useLibraryPlace, readPreference, storePreference } from "../lib/library.ts"
import { FaceCompare, type FaceBox } from "../edit/FaceCompare.tsx"
import { PhotoCritique } from "../components/PhotoCritique.tsx"
import { LookPicker } from "../edit/LookPicker.tsx"
import { useStripVisibility } from "../cull/useStripVisibility.tsx"
import { ArrowLeftRight, Pin, X, ZoomIn, ZoomOut, ChartNoAxesColumn, SunMedium, Thermometer, Aperture, Heart, ChevronLeft, ChevronRight, Undo2, Redo2, ChevronDown, PanelRightClose, PanelRightOpen, Columns2, RotateCcw, SlidersHorizontal, Crop, Bandage, ScanFace, ChartSpline, Palette, Ellipsis, LayoutGrid, Download, Sparkles, History, SquareSplitHorizontal } from "lucide-react"
import { ProofSheet } from "../edit/ProofSheet.tsx"
import * as Slider from "@radix-ui/react-slider"
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { SampleGuide } from "../components/SampleGuide.tsx"
import { useNavigate, useParams, useSearchParams } from "react-router-dom"

import { ColorGradingPanel } from "../components/ColorGradingPanel.tsx"
import { DevelopCanvas, type ViewMode } from "../edit/DevelopCanvas.tsx"
import { sameBox, type Inspection } from "../cull/geometry.ts"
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
import { useFaceFraming } from "../edit/useFaceFraming.ts"
import { emptyRecipe, recipeFrom, type CropRecipe } from "../edit/recipe.ts"
import { lookGroups, standardGroups } from "../edit/groups.ts"
import { TransferHistory, type TransferResult } from "../edit/TransferHistory.tsx"
import { PasteBar, SelectiveSyncModal, type Groups, type Transfer } from "../edit/SelectiveSync.tsx"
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

const QUICK_DEFAULTS = ["Exposure2012","Contrast2012","Highlights2012","Shadows2012","Temperature","Vibrance"]
const QUICK_PORTRAIT = ["Exposure2012","Temperature","Tint","Highlights2012","Texture","Clarity2012"]
function readQuick() {
  const saved = new Set(readPreference("studio-quick-sliders")?.split(","))
  const names = Array.from(saved).filter(name=>GROUPS.some(([,rows])=>rows.includes(name)))
  return names.length ? names : QUICK_DEFAULTS
}

function QuickSettings({selected,save}:{selected:string[];save:(names:string[])=>void}) {
  const [draft,setDraft]=useState<string[]|null>(null)
  return <>
    <div className="quick-caption">
      <strong>Quick adjustments</strong>
      <button onClick={()=>setDraft(selected)} aria-label="Customize quick adjustments">Customize</button>
    </div>
    <Modal testId="choose-sliders" title="Quick adjustments" open={draft!==null}
      onOpenChange={open=>{if(!open)setDraft(null)}} focusTitle
      footer={<div className="quick-footer">
        <button onClick={()=>setDraft(QUICK_DEFAULTS)}>Restore defaults</button>
        <button onClick={()=>setDraft(null)}>Cancel</button>
        <button disabled={!draft?.length} onClick={()=>{
          if(draft?.length){
            const names=draft
            save(names)
            storePreference("studio-quick-sliders",names.join(","))
            setDraft(null)
          }
        }}>Done</button>
      </div>}>
      <div className="slider-choices">
        <p>Pick sliders in the order you use them. Changes stay on this Mac.</p>
        <div className="quick-starters" role="group" aria-label="Starting sets">
          <button aria-pressed={draft?.join()===QUICK_DEFAULTS.join()} onClick={()=>setDraft(QUICK_DEFAULTS)}>Everyday</button>
          <button aria-pressed={draft?.join()===QUICK_PORTRAIT.join()} onClick={()=>setDraft(QUICK_PORTRAIT)}>Portrait</button>
        </div>
        {draft && GROUPS.map(([title,rows])=><fieldset key={title}>
          <legend>{title}</legend>
          <div>{rows.map(name=>{
            const on=draft.includes(name)
            return <button key={name} aria-pressed={on}
              onClick={()=>setDraft(on?draft.filter(n=>n!==name):[...draft,name])}>
              {on && <span aria-hidden="true" className="quick-rank">{draft.indexOf(name)+1}</span>}{LABELS[name]||name}
            </button>
          })}</div>
        </fieldset>)}
        {!draft?.length && <p role="status">Choose at least one slider.</p>}
      </div>
    </Modal>
  </>
}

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
  const [favorite,setFavorite]=useState<{id:string;token:string|null}>()
  const [savingFavorite,setSavingFavorite]=useState(false)
  const [loadedDetail, setLoadedDetail] = useState<{id:string; edited:boolean}>()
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
  const [reference,setReference]=useState<{shoot:string;id:string}>()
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
  const [source,setSource] = useState<{id:string;groups:Groups}>()
  const [historyOpen,setHistoryOpen] = useState(false)
  const [batchNotice,setBatchNotice] = useState<{text:string;action:string}>()
  const [transfer,setTransfer] = useState<Transfer>()
  const [transferError,setTransferError] = useState("")
  const [autoSync, setAutoSync] = useState(false)
  const [check,setCheck]=useState<SpotCheck>()
  const [checkBaseline,setCheckBaseline]=useState<number>()
  const [syncing, setSyncing] = useState(false)
  const [tool, setTool] = useState<"adjust" | "crop" | "heal" | "touchup" | "curves" | "color">("adjust")
  const [colorSrc, setColorSrc] = useState<string | null>(null)
  const [searchParams,setSearchParams] = useSearchParams()
  const [recipe, setRecipe] = useState<CropRecipe>(emptyRecipe())
  const [healSize, setHealSize] = useState(0.04)
  const [healFeather, setHealFeather] = useState(0.45)
  const [straightenDrag, setStraightenDrag] = useState(false)
  const [savingColor, setSavingGrade] = useState(false)
  const [savingLocal, setSavingLocal] = useState(false)
  const [pendingWrites, setPendingWrites] = useState(0)
  const [quickNames,setQuickNames]=useState(readQuick)
  const [quick,setQuick]=useState(()=>readPreference("studio-adjustment-view")==="quick")
  const [warnings,setWarnings]=useState(clearWarnings)
  const [histogram,setHistogram]=useState(()=>readPreference("studio-histogram")!=="hidden")
  function changeView(isQuick:boolean) {
    setModifiedOnly(false)
    setQuick(isQuick)
    storePreference("studio-adjustment-view",isQuick?"quick":"all")
  }
  const [modifiedOnly, setModifiedOnly] = useState(false)
  const [collapsed, setCollapsed] = useState<string[]>([])
  const writes = useRef(new Map<string, Promise<Prediction>>())
  const savingGrade = decision.pending > 0 || savingColor || savingLocal || syncing || pendingWrites > 0
  const [localRevisions, setLocalRevisions] = useState<Record<string, number>>({})
  const [presetName,setPresetName] = useState<string|null>(null)
  const [presetError,setPresetError] = useState("")
  const [savingPreset,setSavingPreset] = useState(false)
  const [looksOpen, setLooksOpen] = useState<"browse"|"compare"|null>(null)
  const film=useStripVisibility("edit")
  const [finishId,setFinishId]=useState("")
  const [actionsOpen, setActionsOpen] = useState(false)
  const [panelOpen, setPanelOpen] = usePhotoInspector("edit")
  const [detectedFaces, setFaceBoxes] = useState<FaceBox[]>([])
  const [selectedFace,setSelectedFace] = useState(0)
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
  const [profileOptions,setProfileOptions]=useState<{version:string;label:string}[]>([])
  const [profileVersion,setProfileVersion]=useState("")
  const runningEdit = useRef<AbortController | null>(null)
  useEffect(() => () => runningEdit.current?.abort(), [shootId])
  const [shootLook, setShootLook] = useState("ey@1.0.0")
  const [pendingLook, setPendingLook] = useState<string>()
  const [lookId, lookVersion] = (pendingLook ?? prediction?.preset ?? shootLook).split("@")
  const holdView = useRef<ViewMode | null>(null)
  const [peekBefore, setPeekBefore] = useState(false)
  const {root:workspaceRoot,entry,remember}=useWorkspaceView(frameId,"edit")
  const [matched,setMatched]=useState(!!entry?.width)
  const [scale,changeScale]=useState<Inspection["scale"]>(matched ? 1 : 0)
  function setScale(value:Parameters<typeof changeScale>[0]){
    setMatched(false)
    changeScale(value)
  }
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
  // A comparison can span the whole shoot, even when the working set is filtered.
  // It never changes the selection, export queue or copied settings.
  const references=useMemo(()=>frames?.filter(f=>f.has_edit===1 && !f.preview_only) ?? [],[frames])
  const pinned=useMemo(()=>reference && reference.shoot===shootId ? references.find(f=>f.id===reference.id) : undefined,[reference,shootId,references])
  const candidates=useMemo(()=>references.filter(f=>f.id!==activeId),[references,activeId])
  const pinnedIndex=useMemo(()=>pinned?candidates.indexOf(pinned):-1,[candidates,pinned])
  const canSwap=useMemo(()=>!!pinned && queue.some(f=>f.id===pinned.id),[pinned,queue])
  function chooseReference(id:string){
    if (!shootId || savingGrade || editing) return
    setReference({shoot:shootId,id})
    setCompareFaces(false)
    setScale(0)
    setTool("adjust")
    setView("after")
  }
  const livePreview = useMemo(()=>createLivePreview(activeId),[activeId])
  const steps = activeId ? histories.get(activeId) : undefined
  const previous = steps?.past.at(-1)
  const nextStep = steps?.future.at(-1)
  const position = useMemo(()=>queue.findIndex(f=>f.id===activeId),[queue,activeId])
  const strip = useRef<HTMLDivElement>(null)
  const [warmSrc,setWarmSrc] = useState("")
  const [detailFailed,setDetailFailed] = useState(false)
  const [previewAttempt, retryPreview] = useState(0)
  const [detailAttempt,retryDetail] = useState(0)

  // Reuse only the exact rendered revision already displayed in this strip.
  // Never substitute the original, the last photo or an in-flight adjustment.
  function preparePreview(id:string) {
    const url = renderUrl(id,"after",renderRevision(id))
    const ready = !writes.current.has(id) && Array.from(
      strip.current?.querySelectorAll<HTMLImageElement>(".filmstrip-slot img") ?? []
    ).some(img=>img.getAttribute("src")===url && img.complete && img.naturalWidth>0)
    setWarmSrc(ready ? url : "")
  }

  function visit(id:string) {
    if(id===activeId) return
    preparePreview(id)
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
      preparePreview(nextPhoto.id)
      if(!batch) setSelected(current=>current.length===1 && current[0]===frame.id ? [nextPhoto.id] : current)
      navigate(`/shoots/${shootId}/edit/${nextPhoto.id}`,{state:{review},replace:true})
    }))
  }
  useLibraryPlace(shootId, proofOpen ? undefined : activeId, "edit", activeIndex,review,
    filtered ? position : -1,queue.length,review?.v2Filter==="picked")
  const touch = usePortraitTouchUp(tool === "touchup" ? activeId : undefined)
  const sourceFrame = useMemo(()=>source && frames?.find(f=>f.id===source.id),[frames,source])
  const destinations = useMemo(()=>{
    if(!source) return []
    const ids=new Set(selected.length ? selected : activeId ? [activeId] : [])
    ids.delete(source.id)
    return queue.filter(frame=>ids.has(frame.id))
  },[source,selected,activeId,queue])
  const primaryId = activeId && selected.includes(activeId) ? activeId : selected[0]
  const framing=useFaceFraming(activeId,detectedFaces,recipe)
  const faceBoxes=framing.boxes
  const faceIndex=Math.max(0,framing.indices.indexOf(selectedFace))
  const faceReady = !!(prediction && faceBoxes.length && tool === "adjust" && !geometry.current.has(activeId ?? ""))
  const inspecting = compareFaces && faceReady
  const showAdjustment = useCallback(()=>{
    if(inspecting) return
    setView(current=>current==="before" ? "after" : current)
  },[inspecting])
  function stepFace(delta:number) {
    if(faceBoxes.length) setSelectedFace(framing.indices[(faceIndex+delta+faceBoxes.length)%faceBoxes.length])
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
    const payload = await api<{ frames: Frame[] }>(`/shoots/${shootId}/frames?review=true`)
    setFrames(payload.frames)
    const id = frameId || payload.frames[0]?.id
    if (id && id !== frameId) navigate(`/shoots/${shootId}/edit/${id}${searchParams.size ? "?"+searchParams.toString() : ""}`, { replace: true })
    if (id) await loadPrediction(id)
    else { setLoadedDetail(undefined); setPrediction(null) }
  }

  async function loadPrediction(id: string) {
    if (liveId.current && liveId.current !== id) return
    const gen = ++predGen.current
    // Returning to a frame must read its last completed adjustment.
    await writes.current.get(id)
    if (gen !== predGen.current) return
    const detail = await api<Frame & { prediction: Prediction | null; favorite_token?:string }>(`/frames/${id}`)
    if (gen !== predGen.current || liveId.current !== id) return
    const repaired = (box:FaceBox) => detail.blink_patch?.sources?.some(s=>sameBox(box,s.bbox)) ?? false
    setFaceBoxes((detail.faces ?? []).flatMap(f => f.main && f.bbox?.length === 4 &&
      f.bbox.every(Number.isFinite) && f.bbox[2] > 0 && f.bbox[3] > 0 ? [f.bbox] : [])
      .sort((a,b) => Number(repaired(b)) - Number(repaired(a)) || a[0] - b[0]))
    // A sync, snapshot or another editor may have replaced this frame's grade.
    setHistories(current => {
      const saved = current.get(id)
      if (!saved || (detail.prediction && saved.signature === sliderSignature(detail.prediction))) return current
      const next = new Map(current)
      next.delete(id)
      return next
    })
    setFavorite({id,token:detail.favorite_token??null})
    setLoadedDetail({id, edited:!!detail.prediction})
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
    void api<{frames:Frame[]}>(`/shoots/${shootId}/frames?review=true`, {signal:request.signal})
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
    const request = new AbortController()
    void api<{personal_version?:string;shipped_version?:string;previous?:{version:string};active:string}>("/personal-style",{signal:request.signal})
      .then(data=>{
        const choices = [
          {key:"shipped",label:"Studio—Y default",version:data.shipped_version},
          {key:"personal",label:data.previous?"Latest personal":"Personal",version:data.personal_version},
          {key:"previous",label:"Previous personal",version:data.previous?.version},
        ]
        setProfileOptions(choices.flatMap(item=>item.version ? [{
          version:item.version,label:item.label+(data.active===item.key?" · Active":"")
        }] : []))
        setProfileVersion(choices.find(item=>item.key===data.active)?.version ?? "")
      })
      .catch(()=>undefined)
    void api<{ presets: PresetInfo[] }>("/presets")
      .then((payload) => {
        const active = payload.presets.filter((preset) => preset.status === "active")
        const unique = new Map<string, PresetInfo>()
        for (const preset of active) unique.set(preset.id, preset)
        setLooks([...unique.values()])
      })
      .catch(() => undefined)
    return ()=>request.abort()
  }, [shootId])

  const [shownFrame, setShownFrame] = useState(frameId)
  if (shownFrame !== frameId) {
    setShownFrame(frameId)
    // Returning before the intervening request resolves still needs a fresh read.
    setLoadedDetail(current=>current && {...current,id:""})
    setDetailFailed(false)
    setModifiedOnly(false)
    setCompareFaces(false)
    setFaceBoxes([])
    setSelectedFace(0)
    setScale(0)
    setPendingLook(undefined)
    setPrediction(null)
    if (frameId && !batch && !selected.length) setSelected([frameId])
  }

  useEffect(() => {
    if (!frameId) return
    healPast.current = []
    sessionStorage.setItem("aos-active-frame", frameId)
    let cancelled = false
    void loadPrediction(frameId).catch(()=>{
      if(!cancelled && liveId.current===frameId) setDetailFailed(true)
    })
    return ()=>{cancelled=true}
  }, [frameId,detailAttempt])

  const panel = searchParams.get("panel")
  const [lastPanel, setLastPanel] = useState<string | null>(null)
  if (panel !== lastPanel) {
    setLastPanel(panel)
    if (panel === "curves" || panel === "color") setTool(panel)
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
      // The next shortcut may arrive in this same turn. Sync and paste must
      // see the new working set, especially after clearing a large selection.
      if (name === "select-all" || name === "select-none") {
        flushSync(()=>{
          if (name === "select-all") setScope("selection")
          setSelected(name === "select-all" ? queue.map(frame=>frame.id) : [])
        })
        return
      }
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

  function openSelective(mode:Transfer["mode"]) {
    if (savingGrade || editing) return
    if (!prediction && mode==="copy") return setNotice("Run edit before copying adjustments.")
    const from=mode==="sync" ? primaryId : mode==="copy" ? activeId : source?.id
    const origin=frames?.find(frame=>frame.id===from)
    if(!origin) return setNotice("Copy adjustments first.")
    const ids=new Set(selected)
    const targets=mode==="paste" ? destinations : mode==="sync"
      ? queue.filter(frame=>frame.id!==from && ids.has(frame.id)) : []
    if ((mode==="sync" || mode==="paste") && !targets.length) return setNotice("Select a different photo to receive settings.")
    const groups=(mode==="paste" || mode==="update") && source ? source.groups : standardGroups()
    setTransferError("")
    setTransfer({mode,source:origin,targets,groups})
  }

  const picks = queue.filter(frame => frame.pick === 1).map(frame => frame.id)
  const unedited = useMemo(()=>queue.filter(frame=>frame.has_edit===0).map(frame=>frame.id),[queue])
  const editIds = scope === "unedited" ? unedited : scope === "review" ? queue.map(f=>f.id) : scope === "picks" ? picks : scope === "selection" ? selected :
    scope === "photo" ? (activeId ? [activeId] : []) : undefined
  const editCount = editIds?.length ?? frames?.length ?? 0

  const liked = !!favorite?.token && favorite.id===activeId
  async function toggleFavorite() {
    if(!activeId || favorite?.id!==activeId || savingFavorite || editing || savingGrade || (!liked && !prediction)) return
    const id=activeId
    setSavingFavorite(true)
    try {
      const result=await api<{token:string|null;count:number}>(`/frames/${id}/favorite`,{
        method:"POST",body:JSON.stringify({
          favorite:!liked,token:favorite.token,prediction_id:prediction?.prediction_id,
          values:Object.fromEntries((prediction?.sliders??[]).map(row=>[row.name,row.value]))
        })
      })
      if(liveId.current===id){
        setFavorite({id,token:result.token})
        setNotice(result.token ? `Saved for style training · ${result.count} ${result.count===1?"favorite":"favorites"}` :
          "Removed from future training.")
      }
    } catch(err) {
      if(liveId.current===id) setError(err instanceof Error ? err.message : "Couldn’t update this favorite.")
    } finally {setSavingFavorite(false)}
  }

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
          unedited_only: scope==="unedited" || undefined,
          profile_version: profileOptions.length>1 ? profileVersion || undefined : undefined,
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
        if(name==="Exposure2012" && check && currentCheck(check)===id)
          setCheckBaseline(previous=>previous??row.value)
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
        if (autoSync && !pinned && !check && action === "set" && value !== null && selected.length >= 2) {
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

  // A write changes the toolbar immediately. Keep the other adjustment controls
  // out of that render without capturing an old prediction or sync selection.
  const currentSave = useRef(saveSlider)
  useLayoutEffect(() => { currentSave.current = saveSlider })
  const commitAdjustment = useCallback((edit: Adjustment) => currentSave.current(edit), [])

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

  async function refreshTransfer(result:TransferResult, message:string) {
    const {applied,history,refresh_failed}=result
    forgetSteps(applied)
    if(applied.length) setLocalRevisions(previous=>{
      const next={...previous}
      for(const id of applied) next[id]=(next[id]??0)+1
      return next
    })
    setBatchNotice(history ? {text:message,action:history.action==="undo"?"Undo":"Redo"} : undefined)
    setNotice(message)
    if(refresh_failed?.length) setError(`Settings saved. Preview or XMP refresh failed for ${refresh_failed.length} photos.`)
    if(liveId.current && applied.includes(liveId.current)) {
      await loadPrediction(liveId.current).catch(()=>setError("Settings saved. Reopen this photo to refresh the preview."))
    }
  }

  async function restoreTransfer(plan:{token:string;eligible:string[];action:string}) {
    if(savingGrade || editing) return
    setSyncing(true)
    setError(null)
    try {
      const result=await api<TransferResult>(`/shoots/${shootId}/transfer-history`,{
        method:"POST",body:JSON.stringify({token:plan.token,eligible:plan.eligible})
      })
      setHistoryOpen(false)
      const count=result.applied.length
      const protectedCount=result.skipped?.length ?? 0
      await refreshTransfer(result,(plan.action==="undo"?"Restored ":"Reapplied settings to ")+count+
        (count===1?" photo":" photos")+(protectedCount?` · ${protectedCount} protected`:""))
    } finally {setSyncing(false)}
  }

  async function savePhotoPreset() {
    if(!presetName?.trim() || savingPreset || savingGrade || editing || !prediction || prediction.frame_id!==activeId) return
    setSavingPreset(true)
    setPresetError("")
    try {
      const sliders=Object.fromEntries(prediction.sliders.map(row=>[row.name,row.value]))
      const saved=await api<PresetInfo>("/presets/custom",{method:"POST",body:JSON.stringify({
        name:presetName.trim(),sliders,source_id:prediction.preset.split("@")[0],
      })})
      setLooks(current=>[saved,...current.filter(item=>item.id!==saved.id)])
      setPresetName(null)
      setNotice("Saved "+saved.display_name+" in Presets on this Mac.")
    } catch(err) {
      setPresetError(err instanceof Error ? err.message : "Couldn’t save this preset.")
    } finally {setSavingPreset(false)}
  }

  async function applySettings(origin:Frame,groups:Groups,ids:string[],mode:"paste"|"sync") {
    if(savingGrade || editing || !ids.length) return
    setSyncing(true)
    setTransferError("")
    setError(null)
    try {
      const result = await api<TransferResult>(`/shoots/${shootId}/selective-sync`,{
        method:"POST",body:JSON.stringify({source_id:origin.id,frame_ids:ids,groups})
      })
      setTransfer(undefined)
      const count=result.applied.length
      await refreshTransfer(result,count ? `${mode==="paste"?"Applied settings":"Synced"} from ${origin.filename} to ${count} of ${ids.length}.` : "No matching adjustments were applied.")
    } catch(err) {
      const message=err instanceof Error ? err.message : copy["E-EDT-01"]
      if(transfer) setTransferError(message)
      else setError(message)
    } finally {setSyncing(false)}
  }

  function confirmSelective(groups:Groups,ids:string[]) {
    if(!transfer || savingGrade || editing) return
    const {mode,source:origin}=transfer
    if(mode==="copy" || mode==="update") {
      setSource({id:origin.id,groups})
      setTransfer(undefined)
      return
    }
    void applySettings(origin,groups,ids,mode)
  }

  function pasteEdits() {
    if(!source || !sourceFrame) return setNotice("Copy adjustments first.")
    const {groups}=source
    // An off-screen destination, a batch or a spatial adjustment merits a review.
    if(destinations.length!==1 || destinations[0].id!==activeId || groups.heal || groups.local_masks || groups.crop_straighten) {
      openSelective("paste")
      return
    }
    void applySettings(sourceFrame,groups,[activeId],"paste")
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
    if (prediction.frame_id !== id) return
    setNotice(null)
    setStyleIntensity(pct)
    const pending = writes.current.get(id) ?? Promise.resolve(prediction)
    const task = pending.then(async current => {
      let saved = false
      try {
        const result = await api<IntensityResult>(`/shoots/${shootId}/intensity`, {
          method: "POST",
          body: JSON.stringify({ intensity: pct / 100, frame_ids: [id] }),
        })
        if (!result.frames.includes(id)) throw new Error("This photo has no edit to adjust.")
        saved = true
        refreshPhoto(id)
        const detail = await api<{prediction: Prediction | null}>(`/frames/${id}`)
        if (!detail.prediction) throw new Error("The edit is no longer available.")
        if (liveId.current === id && writes.current.get(id) === task) {
          setPrediction(detail.prediction)
          setError(null)
          setNotice(`Style intensity ${pct}%.`)
        }
        return detail.prediction
      } catch (err) {
        if (liveId.current === id && writes.current.get(id) === task) {
          if (!saved) setStyleIntensity(Math.round((current.intensity ?? 1) * 100))
          setError(saved ? "Intensity saved. Reopen the photo to refresh its adjustments."
            : err instanceof Error ? err.message : copy["E-EDT-01"])
        }
        return current
      }
    })
    await trackWrite(id, task)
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

  const changed = new Set(prediction?.sliders.filter(row =>
    GROUPS.some(([,names]) => names.includes(row.name)) && Math.abs(row.value - row.predicted) > 0.0001
  ).map(row => row.name))
  const clamped = (prediction?.sliders || []).filter((row) => row.clamped)
  const meterAfter = inspecting || (canZoom && view!=="before")
  const histogramSrc = activeId && !inspecting && view === "before" ? renderUrl(activeId, "before", rev) : afterSrc
  // Keep the strip stable while the next frame loads. An unresolved prediction
  // must not trigger a full RAW preview or flash the unedited controls.
  const detailPending = !!activeId && !prediction && loadedDetail?.id !== activeId
  const warm = detailPending && tool==="adjust" && view==="after" && !!warmSrc && warmSrc===afterSrc
  const showStage = !!prediction || warm
  const stripSource = (frame:Frame) => {
    const edited = frame.id===activeId && !detailPending ? !!prediction :
      frame.has_edit ?? (prediction || loadedDetail?.edited || rev>0)
    return edited ? renderUrl(frame.id, "after", renderRevision(frame.id)) : previewUrl(frame.id, "screen", 0)
  }
  const currentPhoto=frames?.[activeIndex]
  const repair = currentPhoto?.blink_patch
  const faceRepair = inspecting && repair?.sources?.find(s=>sameBox(detectedFaces[framing.indices[faceIndex]],s.bbox))
  const donor = faceRepair && frames?.find(f=>f.id===faceRepair.donor_frame_id)
  const comparing=!!pinned && !!currentPhoto && pinned.id!==activeId && canZoom && view==="after" && showStage
  function transferReference(){
    if(!pinned || !currentPhoto || pinned.id===activeId || savingGrade || editing || !prediction)return
    setTransferError("")
    setTransfer({mode:"paste",source:pinned,targets:[currentPhoto],groups:lookGroups(),reference:true})
  }
  const liveSettings = {refine:meterAfter && tool==="adjust" && prediction?.frame_id===activeId,
    saving:savingGrade || editing, savedIntensity:prediction?.intensity??1, jpeg:/\.jpe?g$/i.test(currentPhoto?.filename??""),camera:currentPhoto?.camera,
    temp:frames?.[activeIndex]?.as_shot_temp,local:localAdjust,saved:prediction?.local,faces:tool==="adjust" ? framing.masks : [],
    intensity:styleIntensity===Math.round((prediction?.intensity??1)*100)?undefined:styleIntensity/100}
  const intensitySaved=notice===`Style intensity ${styleIntensity}%.`
  const faceLight = prediction && faceBoxes.length > 0 && <section className="face-light" aria-busy={savingLocal} aria-label="Face Light">
    <div>
      <label htmlFor="face-strength"><ScanFace size={16}/>{inspecting && detectedFaces.length>1 ? "Light all faces" : "Face Light"}</label>
      {faceReady && !inspecting && <button type="button" data-testid="inspect-faces"
        onClick={()=>setCompareFaces(open=>!open)}>
        {repair?.sources?.some(source=>framing.indices.some(i=>sameBox(detectedFaces[i],source.bbox))) ? "Check repair" : faceBoxes.length === 1 ? "Compare face" : `Compare ${faceBoxes.length} faces`}
      </button>}
      <output className="num" htmlFor="face-strength">{Math.round((localAdjust.face_light ?? 0)*100)}%</output>
    </div>
    <input id="face-strength" type="range" min={0} max={100} step={1} data-testid="local-face-light"
      aria-valuetext={Math.round((localAdjust.face_light ?? 0)*100)+"%"}
      value={Math.round((localAdjust.face_light ?? 0)*100)}
      onChange={e=>{showAdjustment();setLocalAdjust({...localAdjust,face_light:Number(e.currentTarget.value)/100})}}
      onPointerCancel={()=>setLocalAdjust({...localAdjust,face_light:prediction?.local?.face_light??0})}
      onPointerUp={e=>void applyLocalAdjust({...localAdjust,face_light:Number(e.currentTarget.value)/100})}
      onKeyUp={e=>{if (/^(Arrow|Home|End|Page)/.test(e.key)) void applyLocalAdjust({...localAdjust,face_light:Number(e.currentTarget.value)/100})}}/>
  </section>
  const selectedSet = new Set(selected)
  const checkPool=useMemo(()=>{
    const ids=selected.length>1 ? new Set(selected) : null
    return queue.filter(f=>f.has_edit===1 && !f.preview_only && (!ids || ids.has(f.id)))
  },[queue,selected])
  const target=check && currentCheck(check)
  const checkBusy=savingGrade || editing || (!!target && target===activeId && prediction?.frame_id!==target)
  const exposure=prediction?.sliders.find(item=>item.name==="Exposure2012")?.value
  const corrected=checkBaseline!==undefined && exposure!=null && Math.abs(exposure-checkBaseline)>.005
  function showCheckPhoto(id?:string){
    if(!id || id===activeId) return
    preparePreview(id)
    if(!batch && selected.length<=1) setSelected([id])
    navigate(`/shoots/${shootId}/edit/${id}`,{state:{review},replace:true})
  }
  function moveCheck(next:SpotCheck) {
    setCheckBaseline(undefined)
    setCheck(next)
    showCheckPhoto(currentCheck(next))
  }
  function advanceCheck(){
    if(!check || checkBusy || check.checked.size===check.order.length) return
    if(target && target!==activeId) return showCheckPhoto(target)
    moveCheck(target?checkPhoto(check,corrected):checkRest(check))
  }
  // Stop before rendering a target removed by a filter or a pick.
  const visibleEdits=useMemo(()=>new Set(queue.filter(f=>f.has_edit && !f.preview_only).map(f=>f.id)),[queue])
  if(check && check.order.some(id=>!visibleEdits.has(id) && !check.checked.has(id))){
    setCheck(undefined)
    setNotice("Exposure check ended because the visible photos changed.")
  }
  const exportIds = selected.length ? selected : activeId ? [activeId] : []
  const exportTarget = exportIds.length===1 ? frames?.find(frame=>frame.id===exportIds[0])?.filename : undefined

  useLayoutEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || document.querySelector('[role="dialog"]')) return
      if (event.metaKey || event.ctrlKey || event.altKey) return
      if (event.key === "Escape" && inspecting) {
        setCompareFaces(false)
        return
      }
      const slider=event.target instanceof HTMLElement && event.target.matches('[role="slider"],input[type="range"]')
      if (!event.shiftKey && event.key.toLowerCase()==="k" && meterAfter && showStage && (slider || !typingTarget(event.target))) {
        event.preventDefault()
        if (!event.repeat) setWarnings(toggleWarnings)
        return
      }
      if(check && (slider || !typingTarget(event.target)) && !event.shiftKey && event.key.toLowerCase()==="n"){
        event.preventDefault()
        if(!event.repeat) advanceCheck()
        return
      }
      if (typingTarget(event.target)) return
      const current = frames?.[activeIndex]
      if(!event.shiftKey && event.key.toLowerCase()==="h") {
        event.preventDefault()
        if(!event.repeat) void toggleFavorite()
        return
      }
      if(event.shiftKey && event.key.toLowerCase()==="r" && activeId && !event.isComposing) {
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
    <div ref={workspaceRoot} className="editing-workspace relative flex h-full min-h-0 flex-col overflow-hidden">
      {searchParams.get("guide")==="1" && <SampleGuide ready={!!prediction}
        compare={mode=>{setCompareFaces(false);setTool("adjust");setView(mode);inspector.current?.scrollTo(0,0)}}
        close={()=>{const next=new URLSearchParams(searchParams);next.delete("guide");setSearchParams(next,{replace:true})}}/>}
      <div className="develop-layout flex min-h-0 flex-1 flex-col lg:flex-row">
      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-black">
        <div className="studio-editbar cinema-hide">
          <div className="studio-views" onClick={() => {setCompareFaces(false);if(tool==="touchup") setTool("adjust")}}>
            <button aria-pressed={!inspecting && tool!=="touchup" && view === "after"} data-testid="view-after" onClick={()=>setView("after")}>After</button>
            <button aria-pressed={!inspecting && tool!=="touchup" && view === "before"} data-testid="view-before" onClick={()=>setView("before")}>Before</button>
            <button aria-label="Split" title="Split" aria-pressed={!inspecting && tool!=="touchup" && view === "split"} data-testid="view-split" onClick={()=>setView("split")}><SquareSplitHorizontal/></button>
            <button aria-label="Side by side" title="Side by side" aria-pressed={!inspecting && tool!=="touchup" && view === "side"} data-testid="view-side" onClick={()=>setView("side")}><Columns2/></button>
          </div>
          {!!candidates.length && <PhotoJump reference frames={candidates}
            position={pinnedIndex} visit={chooseReference}
            disabled={savingGrade || editing || !prediction} srcFor={stripSource}/>}
          {frames?.[activeIndex] && <EditReview pinned={reviewPinned} togglePin={togglePin} frame={frames[activeIndex]} count={selected.length}
            decision={decision} disabled={editing}/>}
          <div className="studio-actions">
            <button data-testid="favorite-edit" aria-label="Favorite edit for style training" aria-keyshortcuts="h" aria-pressed={liked}
              title={liked?"Remove from future style training (H)":prediction?"Save these sliders for local style training (H)":"Edit this photo to save a favorite"}
              disabled={savingFavorite || editing || savingGrade || favorite?.id!==activeId || (!liked && !prediction)}
              onClick={()=>void toggleFavorite()}>
              <Heart size={16} fill={liked?"currentColor":"none"}/>
            </button>
            <button aria-label="Editing panel" aria-expanded={panelOpen} aria-controls="develop-inspector"
              title={panelOpen ? "Hide editing panel" : "Show editing panel"} onClick={() => setPanelOpen(!panelOpen)}>
              {panelOpen ? <PanelRightClose size={17}/> : <PanelRightOpen size={17}/>}
            </button>
            <button aria-label="More edit actions" disabled={savingGrade} title="More edit actions" onClick={()=>setActionsOpen(true)}><Ellipsis size={18}/></button>
            <button aria-label="Proof sheet" title="Proof sheet" data-testid="open-proof" disabled={!frames?.length || savingGrade || editing} onClick={()=>setProofOpen(true)}><LayoutGrid size={15}/><span>Proof sheet</span></button>
          </div>
          {prediction && <Button size="sm" variant="primary" data-testid="open-export" title={exportTarget ? "Export "+exportTarget : "Export "+exportIds.length+" photos"}
            disabled={savingGrade || editing || !frames || !exportIds.length} onClick={event=>{event.currentTarget.focus({preventScroll:true});setDelivery(exportIds);setExportOpen(true)}}><Download size={14}/>Export{selected.length>1 && <span className="export-size">{selected.length}</span>}</Button>}
        </div>
        {check && <SpotCheckBar plan={check} activeId={activeId} busy={checkBusy}
          changed={corrected && !!target && !!check.neighbors.get(target)?.some(id=>!check.checked.has(id))}
          advance={advanceCheck} stop={()=>setCheck(undefined)}/>}
        {pinned && <div className="reference-bar cinema-hide" role="group" aria-label="Reference controls">
          {comparing ? <button className="zoom-both" title="Zoom both photos or return to fit (Z)" aria-pressed={scale!==0}
            onClick={()=>setScale(scale ? 0 : 1)}>{scale?<ZoomOut size={15}/>:<ZoomIn size={15}/>}{scale?"Fit both":"Zoom both"}</button> :
            <span title={pinned.filename}><Pin size={14}/><strong>{pinned.filename}</strong></span>}
          {pinned.id===activeId ? <small>Open another photo to compare</small>
            : comparing ? <>
              <button title="Swap the reference and editing photos" aria-label="Swap comparison photos"
                disabled={savingGrade || editing || !prediction || !canSwap || !currentPhoto?.has_edit || !!currentPhoto.preview_only}
                onClick={()=>{if(activeId){chooseReference(activeId);visit(pinned.id)}}}><ArrowLeftRight size={15}/><span>Swap</span></button>
              <button disabled={savingGrade || editing || !prediction} onClick={transferReference}
                title="Choose which settings to copy to this photo"><SlidersHorizontal size={14}/>Copy settings…</button>
            </> : !detailPending && (prediction ?
              <button onClick={()=>chooseReference(pinned.id)} disabled={savingGrade || editing}>Resume comparison</button> :
              <small>Choose an edited photo to compare</small>)}
          {autoSync && <small>Auto-sync paused</small>}
          <button aria-label="Remove reference" title="Remove reference" onClick={()=>setReference(undefined)}><X size={15}/></button>
        </div>}
        {reviewFrame && <PhotoCritique key={reviewFrame} id={reviewFrame} close={() => setReviewFrame("")} />}
        <Modal open={presetName!==null} onOpenChange={open=>{if(!open && !savingPreset) setPresetName(null)}} title="Save as preset">
          <form onSubmit={event=>{event.preventDefault();void savePhotoPreset()}}>
            <p>Save this photo’s develop sliders as a reusable starting point. Crops, masks, repairs and healing stay with the photo.</p>
            <label className="mt-4 block">Preset name
              <input className="studio-input mt-1 w-full" maxLength={60} disabled={savingPreset}
                value={presetName??""} onChange={e=>setPresetName(e.target.value)} placeholder="Evening portraits"/>
            </label>
            {presetError && <p role="alert">{presetError}</p>}
            <div className="mt-5 flex justify-end gap-2">
              <Button type="button" disabled={savingPreset} onClick={()=>setPresetName(null)}>Cancel</Button>
              <Button type="submit" variant="primary" disabled={!presetName?.trim() || savingPreset || savingGrade || editing}>
                {savingPreset?"Saving…":"Save preset"}
              </Button>
            </div>
          </form>
        </Modal>
        {finishId && <FinishCopy key={finishId} id={finishId} close={()=>setFinishId("")}/>}
        <Modal open={actionsOpen} onOpenChange={setActionsOpen} title="Photo actions" testId="photo-actions" wide>
          <div className="photo-action-groups" onClick={e=>{if ((e.target as Element).closest("button")) setActionsOpen(false)}}>
            <section aria-label="Adjustments">
              <h3>Adjustments</h3>
              <button data-testid="open-copy" disabled={!prediction} onClick={()=>openSelective("copy")}>Copy adjustments <kbd>⇧⌘C</kbd></button>
              <button data-testid="paste-edits" disabled={!prediction || syncing || savingGrade || editing || !sourceFrame || !destinations.length} onClick={()=>void pasteEdits()}>
                {sourceFrame ? `Paste from ${sourceFrame.filename} · ${destinations.length} selected` : "Paste adjustments"} <kbd>⇧⌘V</kbd></button>
              <button disabled={!prediction?.sliders.length || savingGrade || editing || prediction.frame_id!==activeId}
                onClick={()=>{setPresetError("");setPresetName("")}}>Save as preset…</button>
              <button disabled={savingGrade || editing || (!check && checkPool.length<2)}
                title="Review one edited photo in ten per camera. Adjust exposure to check nearby frames next."
                onClick={()=>{if(check) setCheck(undefined);else {setView("after");setTool("adjust");setCompareFaces(false);moveCheck(beginCheck(checkPool))}}}>
                {check?"End exposure check":"Spot check exposure"}
                {!check && <span>{checkPool.length} {selected.length>1?"selected":"edited"}</span>}
              </button>
              <button data-testid="review-batch" disabled={savingGrade || editing || !frames}
                onClick={()=>setHistoryOpen(true)}>Paste and sync history…</button>
              <button disabled={!prediction || savingGrade || editing || syncing || selected.length<2} onClick={()=>openSelective("sync")}>
                Sync adjustments <span>{selected.length>1 ? selected.length+" selected" : "Select 2+ photos"}</span>
              </button>
            </section>
            <section aria-label="Delivery">
              <h3>Delivery</h3>
              <button disabled={!prediction || savingGrade || editing || !activeId} onClick={()=>activeId && setFinishId(activeId)}>
                Finish a copy… <span>Cutout · Erase · 2×</span>
              </button>
              <button data-testid="export-jpeg" disabled={!prediction} onClick={()=>void exportStill("jpeg")}>Quick export JPEG</button>
              <button data-testid="export-tiff" disabled={!prediction} onClick={()=>void exportStill("tiff")}>Quick export TIFF</button>
            </section>
            <section aria-label="Sidecars">
              <h3>Sidecars</h3>
              <button data-testid="lightroom-review" disabled={!prediction || savingGrade || editing}
                onClick={()=>navigate(`/shoots/${shootId}/write`,{state:{selection:selected,activeId}})}>Review Lightroom sidecars… <kbd>⇧⌘W</kbd></button>
              <button data-testid="export-xmp" disabled={!prediction || savingGrade || editing} onClick={()=>void exportXmp()}>Quick stage XMP · All edited photos</button>
              <button data-testid="read-xmp" disabled={!frames?.length} onClick={()=>void readSidecars()}>Read XMP</button>
            </section>
            <section aria-label="Current photo">
              <h3>Current photo</h3>
              <button data-testid="open-critique" disabled={!prediction || !activeId || editing || savingGrade}
                onClick={() => activeId && setReviewFrame(activeId)}>Photo critique · OpenAI BYOK</button>
              <button disabled={!prediction || editing || savingGrade} data-testid="reset-ai" onClick={()=>void resetAi()}>Reset to AI</button>
              <button disabled={!prediction || editing || savingGrade} data-testid="reset-raw" onClick={()=>void resetRaw()}>Reset to original</button>
            </section>
          </div>
          {prediction?.model_version && <p className="mt-4 text-xs" data-testid="model-version">Editing model · {prediction.model_version}</p>}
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
          <p className={notice.startsWith("Style intensity ") ? "sr-only" : "edit-feedback"} role="status" data-testid="edit-notice">
            {notice}
            {batchNotice?.text===notice && <button className="batch-action" disabled={savingGrade || editing}
              onClick={()=>{setNotice(null);setHistoryOpen(true)}}>{batchNotice.action}</button>}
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
        {detailFailed && detailPending && <div role="alert" className="edit-feedback">
          Couldn’t load photo settings.
          <button className="batch-action" onClick={()=>{setDetailFailed(false);retryDetail(n=>n+1)}}>Retry settings</button>
        </div>}
        {detailPending && !warm && frames?.length ? <div className="min-h-0 flex-1" aria-busy={!detailFailed} aria-label="Loading photo"/> : null}
        {frames !== null && frames.length > 0 && !detailPending && !prediction && activeId && (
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
          className="photo-stage relative min-h-0 flex-1 overflow-hidden" aria-busy={warm && !detailFailed} hidden={!showStage} style={!showStage ? {display:"none"} : undefined}
          data-photo-stage=""
          data-testid="edit-stage"
        >
        {inspecting && activeId && <FaceCompare repairLabel={faceRepair ? donor ? "Eyes from "+donor.filename : "Eyes repaired" : undefined}
          projection={framing.projection} faceLight={faceLight} live={{warnings,src:afterSrc,preview:livePreview,rows:prediction?.sliders??[],settings:liveSettings}}
          key={"faces-"+activeId} id={activeId} rev={renderRevision(activeId)} boxes={faceBoxes} index={faceIndex} move={stepFace} close={()=>setCompareFaces(false)} />}
        {tool === "touchup" && activeId && <TouchUpStage photoId={activeId} state={touch} />}
        {showStage && activeId && tool !== "touchup" && (
          <DevelopCanvas key={activeId} entry={matched ? entry : undefined} rememberPosition={remember} warnings={meterAfter ? warnings : undefined} repaired={!!repair} preview={livePreview} rows={prediction?.sliders??[]} hidden={inspecting}
            settings={liveSettings}
            onRetry={()=>retryPreview(n=>n+1)}
            subject={faceReady && faceBoxes.length===1 ? faceBoxes[0] : undefined} frame={activeId} before={renderUrl(activeId,"before",rev)}
            reference={comparing && pinned && currentPhoto ? {src:renderUrl(pinned.id,"after",renderRevision(pinned.id)),
              name:pinned.filename,target:currentPhoto.filename}:undefined}
            after={afterSrc} mode={view} scale={scale} onScale={setScale} peek={peekBefore}
            geometry={stageTool==="adjust" ? undefined : <StageImage
              src={afterSrc} alt="After" testId="after-image" frameClassName="absolute inset-0"
              tool={stageTool} recipe={recipe} healSize={healSize} healFeather={healFeather}
              straightenDrag={straightenDrag} onCommit={commitGeometry} onError={()=>setError(copy["E-EDT-01"])}
            />}/>
        )}
        {meterAfter && (warnings.shadows || warnings.highlights) &&
          <button className="clip-dismiss" aria-label="Hide clipping warnings" title="Hide clipping warnings (K)" onClick={()=>setWarnings(clearWarnings)}>
            {warnings.shadows && <span className="clip-shadow">Shadows</span>}
            {warnings.highlights && <span className="clip-highlight">Highlights</span>}
            <X size={13} aria-hidden="true"/>
          </button>}
        </div>
      </section>
      {panelOpen && <PanelDivider side="editor"/>}
      <aside ref={inspector} inert={detailPending} aria-busy={detailPending && !detailFailed} id="develop-inspector" hidden={!panelOpen} className="studio-inspector cinema-hide max-h-[42vh] overflow-auto border-t border-[var(--line)] p-3 lg:max-h-none lg:w-[332px] lg:shrink-0 lg:border-l lg:border-t-0" data-testid="edit-panel">
        <div className="meter-header">
          {panelOpen && showStage && activeId && (histogram || tool!=="adjust") && <Histogram key={previewAttempt + ":" + activeId} src={histogramSrc}
            preview={meterAfter ? livePreview : undefined} warnings={warnings} setWarnings={setWarnings}/>}
          <div className="studio-tools" data-adjusting={tool==="adjust" && !!prediction} aria-label="Editing tools">
            {([
              ["adjust","Adjust",SlidersHorizontal],["crop","Crop",Crop],["heal","Heal",Bandage],
              ["touchup","Portrait",ScanFace],["curves","Curves",ChartSpline],["color","Color",Palette],
            ] as const).map(([id,label,Icon])=><button key={id} data-testid={id+"-tool"} aria-pressed={tool===id}
              disabled={!activeId || (!prediction && id !== "adjust" && id !== "touchup")}
              onClick={()=>{inspector.current?.scrollTo(0,0);setCompareFaces(false); setTool(id); if(view==="before" || id==="crop" || id==="heal") setView("after")}}>
              <Icon size={17} strokeWidth={1.6}/>{label}
            </button>)}
          </div>
        </div>
        {(tool!=="adjust" || !prediction) && <h2 className="mb-2 text-[13px] font-medium">{tool === "crop" ? "Crop & straighten" : tool === "heal" ? "Spot heal" : tool === "touchup" ? "Portrait Touch-Up" : tool === "curves" ? "Tone Curve" : tool === "color" ? "Color Grading" : "Adjustments"}</h2>}
        {tool === "touchup" && <TouchUpPanel state={touch} onSave={() => void saveRetouch()} />}
        {tool === "curves" && activeId && prediction && (
          <ToneCurveEditor key={activeId + ":" + (localRevisions[activeId] ?? 0)}
            raw={!!frames?.[activeIndex] && !frames[activeIndex].preview_only && !/\.jpe?g$/i.test(frames[activeIndex].filename)}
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
            <button className="look-jump" title="Go to AI look and batch settings"
              onClick={()=>stylePanel.current?.scrollIntoView({block:"start"})}>
              <Sparkles size={14}/>AI edit<ChevronDown size={13}/>
            </button>
            {looks.length>0 && <button className="preview-looks" aria-label="Preview looks" title="Preview looks against the original"
              disabled={editing} aria-haspopup="dialog" onClick={()=>setLooksOpen("compare")}>
              <LayoutGrid size={14}/><span>Looks</span>
            </button>}
            <button title={histogram?"Hide histogram":"Show histogram"} aria-pressed={histogram} aria-label="Histogram"
              onClick={()=>{setHistogram(!histogram); storePreference("studio-histogram",histogram?"hidden":"visible")}}>
              <ChartNoAxesColumn size={16}/>
            </button>
            <span role="status" className="save-progress">{pendingWrites > 0 ? "Saving…" : ""}</span>
            <button aria-label="Recent adjustments" title="Recent adjustments for this photo" aria-expanded={showSteps}
              aria-controls="recent-adjustments" onClick={() => setShowSteps(open => !open)}><History size={15}/></button>
            <button aria-label="Undo adjustment" title={adjustmentTitle("Undo", previous)} disabled={editing || savingGrade || !previous} onClick={() => void undoEdit()}><Undo2 size={15}/></button>
            <button aria-label="Redo adjustment" title={adjustmentTitle("Redo", nextStep)} disabled={editing || savingGrade || !nextStep} onClick={() => void redoEdit()}><Redo2 size={15}/></button>
          </div>
          <div className="slider-views" role="group" aria-label="Adjustment view">
            <button aria-pressed={!modifiedOnly&&!quick} onClick={()=>changeView(false)}>All</button>
            <button aria-pressed={!modifiedOnly&&quick} onClick={()=>changeView(true)}>Quick</button>
            <button aria-pressed={modifiedOnly} onClick={()=>setModifiedOnly(!modifiedOnly)}
              title="Show adjustments that differ from AI">Changed <span>{changed.size}</span></button>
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
          {modifiedOnly && !changed.size && <button className="adjustment-empty" onClick={() => changeView(false)}>No changes · Show all sliders</button>}
          {quick && !modifiedOnly ? <div className="adjustment-panel quick-panel">
            <QuickSettings selected={quickNames} save={setQuickNames}/>
            {quickNames.map(name=>{
              const row=prediction.sliders.find(r=>r.name===name)
              return row && <SliderField key={activeId + row.name} {...row} live={livePreview} showAdjustment={showAdjustment} onCommit={commitAdjustment}/>
            })}
            {!prediction.sliders.some(r=>quickNames.includes(r.name)) &&
              <button className="adjustment-empty" onClick={()=>changeView(false)}>Unavailable for this photo · Show all</button>}
          </div> : GROUPS.map(([title, names]) => {
            const rows = names.map(name => prediction.sliders.find(row => row.name === name))
              .filter((row): row is SliderRow => !!row && (!modifiedOnly || changed.has(row.name)))
            if (!rows.length) return null
            const SectionIcon = title==="Tone" ? SunMedium : title==="White balance" ? Thermometer : Aperture
            const closed = collapsed.includes(title)
            const count = rows.filter(row => changed.has(row.name)).length
            return (
              <section key={title} className="adjustment-panel">
                <button className="adjustment-section" aria-expanded={!closed}
                  title="Option-click to focus this section or restore all sections"
                  onClick={event => {
                    if(event.altKey) {
                      const others=GROUPS.map(([name])=>name).filter(name=>name!==title)
                      setCollapsed(!closed && others.every(name=>collapsed.includes(name)) ? [] : others)
                      return
                    }
                    setCollapsed(closed ? collapsed.filter(key => key !== title) : [...collapsed, title])
                  }}>
                  <SectionIcon size={16} aria-hidden="true"/>{title}{count > 0 && <span>{count}</span>}<ChevronDown size={14}/>
                </button>
                <div hidden={closed}>
                  {rows.map(row => (
                    <SliderField key={activeId + row.name} {...row} live={livePreview} showAdjustment={showAdjustment} onCommit={commitAdjustment} />
                  ))}
                </div>
              </section>
            )
          })}
        </div>}
        {tool === "adjust" && (
          <div ref={stylePanel} className="look-settings mb-4 space-y-3" data-testid="develop-tools">
            <h3><Sparkles size={14}/>AI look</h3>
            {profileOptions.length>1 && <label className="flex items-center gap-2 text-xs text-[var(--muted)]">
              Profile
              <select className="studio-input min-w-0 flex-1" aria-label="Editing profile" disabled={editing}
                value={profileVersion} onChange={event=>{
                  setProfileVersion(event.target.value)
                  setScope("photo")
                  setNotice("Trying this profile on one photo. Choose a wider scope to edit a batch.")
                }}>
                {profileOptions.map(item=><option key={item.version} value={item.version}>{item.label}</option>)}
              </select>
            </label>}
            <div className="flex items-end gap-2">
            {looks.length > 0 && (
              <button type="button" data-testid="starter-preset" disabled={editing} aria-haspopup="dialog" onClick={()=>setLooksOpen("browse")}
                className="studio-input flex min-w-0 flex-1 items-center justify-between gap-2">
                <span className="truncate">{looks.find(item=>item.id===lookId)?.display_name || lookId}</span>
                <LayoutGrid size={14} className="shrink-0 text-[var(--muted)]"/>
              </button>
            )}
            {looksOpen && looks.length>0 && activeId && <LookPicker key={activeId} shoot={shootId} photo={activeId} looks={looks}
              chosen={lookId} compare={looksOpen==="compare"} close={()=>setLooksOpen(null)}
              select={look=>{setPendingLook(look.id+"@"+look.version);setLooksOpen(null)}}/>}
            </div>
            <div className="flex items-center gap-2">
              <select aria-label="AI edit scope" className="studio-input min-w-0 flex-1" value={scope}
                disabled={editing} onChange={e => setScope(e.target.value)}>
                {filtered && <option value="review">{batch ? "Original selection" : "Filtered"} ({queue.length})</option>}
                <option value="shoot">Entire shoot ({frames?.length ?? 0})</option>
                <option value="photo">This photo</option>
                {(unedited.length>0 || scope==="unedited") &&
                  <option value="unedited" disabled={!unedited.length}>Unedited ({unedited.length})</option>}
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
                <span className="num text-[var(--ink)]">{intensitySaved && <span className="intensity-saved" aria-hidden="true">Saved</span>}{styleIntensity}%</span>
              </span>
              <input
                data-testid="style-intensity"
                aria-label="Style intensity"
                aria-valuetext={styleIntensity+"%"}
                className="mt-1 w-full"
                type="range"
                min={0}
                max={150}
                step={1}
                value={styleIntensity}
                onChange={event=>{showAdjustment();setStyleIntensity(Number(event.target.value))}}
                onPointerCancel={()=>setStyleIntensity(Math.round((prediction?.intensity??1)*100))}
                onKeyUp={event => { if (/^(Arrow|Page|Home|End)/.test(event.key)) void applyStyleIntensity(Number(event.currentTarget.value)) }}
                onPointerUp={(event) => void applyStyleIntensity(Number((event.target as HTMLInputElement).value))}
              />
            </label>}
            {!inspecting && faceLight}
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
                    onChange={event=>{showAdjustment();setLocalAdjust({...localAdjust,[key]:Number(event.currentTarget.value)/100})}}
                    onPointerCancel={()=>setLocalAdjust({...localAdjust,[key]:prediction?.local?.[key]??0})}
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
              checked={autoSync && !pinned && !check}
              disabled={selected.length < 2 || !!pinned || !!check}
              onChange={(event) => setAutoSync(event.target.checked)}
            />
            {check?"Auto-sync paused during exposure check":pinned?"Auto-sync unavailable during comparison":"Auto-sync"}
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
      {historyOpen && <TransferHistory shootId={shootId} frames={frames ?? []} busy={savingGrade || editing}
        close={()=>setHistoryOpen(false)} restore={restoreTransfer}/>}
      {transfer && <SelectiveSyncModal plan={transfer} busy={savingGrade || editing} error={transferError}
        srcFor={stripSource} close={()=>setTransfer(undefined)} confirm={confirmSelective}/>}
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
        <div ref={strip} data-folded={!film.visible} className="edit-strip photo-rail cinema-hide">
          {source && sourceFrame && <PasteBar source={sourceFrame} groups={source.groups}
            total={destinations.length} target={destinations.length===1 ? destinations[0] : undefined}
            busy={savingGrade || editing} review={()=>openSelective("update")} paste={pasteEdits}
            clear={()=>setSource(undefined)}/>}
          <div className="strip-nav">
            {filtered ? <button className="strip-filter" onClick={showShoot} aria-label="Show entire shoot" title={batch ? "Clear selection and show entire shoot" : refinement ? refinement+" · Show entire shoot" : "Show entire shoot"}><span>{batch ? "Selection" : refinement || "Filtered"}</span> ×</button>
              : <span title={currentPhoto?.filename}>{currentPhoto?.filename ?? "Photos"}</span>}
            <div>
              <button aria-label="Previous photo" disabled={!priorPhoto} onClick={()=>visit(priorPhoto.id)}><ChevronLeft/></button>
              <PhotoJump frames={queue} position={position} visit={visit} srcFor={stripSource}/>
              <button aria-label="Next photo" disabled={!nextPhoto} onClick={()=>visit(nextPhoto.id)}><ChevronRight/></button>
            </div>
          </div>
        {film.toggle}
        {film.visible && <PanelDivider side="film"/>}
        {film.visible ? <Filmstrip
          frames={queue}
          activeId={activeId}
          selected={selectedSet}
          editFrames
          referenceId={pinned?.id}
          srcFor={stripSource}
          onOpen={(id, index, event) => onFrameClick(event, id, index)}
          onMeta={id=>{setScope("selection");setSelected(current=>current.includes(id) ? current.filter(item=>item!==id) : [...current,id])}}
        /> : <div className="film-rest"/>}
        {faceReady && <button className="face-jump" data-testid="face-jump" aria-pressed={inspecting}
          aria-label="Compare detected faces" title="Compare faces (F) · Left and right move between faces"
          onClick={()=>setCompareFaces(open=>!open)}><ScanFace size={16}/>{faceBoxes.length}</button>}
        {canZoom && prediction && <div className="inspection-zoom" role="group" aria-label="Preview zoom">
          {([0,1,2] as const).map(level=><button key={level} aria-pressed={!matched && scale===level}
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

// Leave room to adjust both ways even when the model starts on a band edge.
// Keep drag bounds fixed during a gesture. Numeric entry accepts the full legal range.
const SliderField = memo(function SliderField({onCommit, live, showAdjustment, ...row}: SliderRow & {
  live: LivePreview
  showAdjustment: ()=>void
  onCommit: (edit: Adjustment) => Promise<void>
}) {
  const [preview, setPreview] = useState<number>()
  const [draft, setDraft] = useState<string>()
  const sequence = useRef(0)
  const cancel = useRef(false)
  const label = LABELS[row.name] || row.name
  const value = preview ?? row.value
  const exposure = row.name === "Exposure2012"
  const temp = row.name === "Temperature"
  const [low, high] = exposure ? [-5, 5] : temp ? [2000, 50000] : row.name === "Tint" ? [-150, 150] : [-100, 100]
  const step = exposure ? 0.01 : temp ? 10 : 1
  const reach = exposure ? 1 : temp ? 1000 : 20
  const min = Math.max(low, Math.floor(Math.min(row.band_lo, row.value, row.predicted - reach) / step) * step)
  const max = Math.min(high, Math.ceil(Math.max(row.band_hi, row.value, row.predicted + reach) / step) * step)
  const digits = exposure ? 2 : 0
  const display = (n: number) => formatSlider(row.name, Number(n.toFixed(digits)))
  const raw = String(Number(value.toFixed(digits)))
  const text = draft?.trim().replace("−", "-").replace(/\s*(?:EV|K)$/i, "") ?? ""
  const normalized = temp && /^\d{1,2},\d{3}$/.test(text) ? text.replace(",", "") : text.replace(",", ".")
  const parsed = /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(normalized) ? Number(normalized) : NaN
  const invalid = draft !== undefined && (!draft.trim() || !Number.isFinite(parsed) || parsed < low || parsed > high)

  const pending = draft!==undefined && !invalid && parsed!==Number(raw) ? Number(parsed.toFixed(digits)) : preview
  // Numeric entry can extend beyond the normal drag band. Keep the thumb,
  // baseline and accessible value in sync with the same rounded draft.
  const shown = pending ?? value
  // Keep neutral aligned across signed controls, even with asymmetric AI bands.
  // Temperature is absolute (kelvin) and retains its local range.
  const radius = Math.max(Math.abs(min), Math.abs(max), Math.abs(shown))
  const sliderMin = temp ? Math.min(min, shown) : -radius
  const sliderMax = temp ? Math.max(max, shown) : radius
  const delta = Number(shown.toFixed(digits)) - Number(row.predicted.toFixed(digits))
  const position = (n:number) => 100 * Math.max(0, Math.min(1, (n - sliderMin) / (sliderMax - sliderMin || 1)))
  const marker = position(row.predicted)
  const zero = position(0)
  const current = position(shown)
  useLayoutEffect(()=>{
    live.change(row.name,pending)
    if(pending!==undefined) showAdjustment()
  },[live,row.name,pending,showAdjustment])
  useLayoutEffect(()=>()=>live.change(row.name),[live,row.name])

  const dragging=useRef(false)
  function save(next: number | null) {
    dragging.current=false
    const token = ++sequence.current
    setPreview(next ?? row.predicted)
    void onCommit({name:row.name, value:next}).finally(() => {
      if (sequence.current === token) setPreview(undefined)
    })
  }

  // A label drag is relative to the current edit. Accumulate motion so that changing
  // precision mid-gesture never moves the result back towards the starting value.
  const scrub=useRef<{pointer:number;start:number;last:number;value:number;moved:boolean} | null>(null)
  const [scrubbing,setScrubbing]=useState(false)
  useLayoutEffect(()=>{
    if(!scrubbing)return
    const abort=()=>{
      scrub.current=null
      setScrubbing(false)
      setPreview(undefined)
    }
    const escape=(event:KeyboardEvent)=>{
      if(event.key!=="Escape")return
      event.preventDefault()
      event.stopPropagation()
      abort()
    }
    window.addEventListener("keydown",escape,true)
    window.addEventListener("blur",abort)
    return ()=>{
      window.removeEventListener("keydown",escape,true)
      window.removeEventListener("blur",abort)
    }
  },[scrubbing])
  function scrubValue(event:React.PointerEvent) {
    const drag=scrub.current
    if(!drag || drag.pointer!==event.pointerId || row.locked)return
    if(!drag.moved && Math.abs(event.clientX-drag.start)<3)return
    drag.moved=true
    const scale=step*(temp || exposure ? 1 : .5)*(event.shiftKey ? .25 : 1)
    drag.value=Math.max(low,Math.min(high,drag.value+(event.clientX-drag.last)*scale))
    drag.last=event.clientX
    return Number(drag.value.toFixed(digits))
  }

  return (
    <div className="studio-slider" data-changed={Math.abs(delta) > 0.0001} data-slider={row.name} data-scrubbing={scrubbing}>
      <span className="flex items-center justify-between gap-2">
        <span className={row.locked ? undefined : "scrub-label"}
          title={row.locked ? copy["T-LOCK-01"] : "Drag to adjust · Shift for fine control · Esc to cancel · Double-click to reset to AI"}
          onPointerDown={event=>{
            if(row.locked || !event.isPrimary || event.button!==0 || scrub.current || draft!==undefined)return
            event.currentTarget.setPointerCapture(event.pointerId)
            scrub.current={pointer:event.pointerId,start:event.clientX,last:event.clientX,value,moved:false}
            setScrubbing(true)
          }}
          onPointerMove={event=>{
            const next=scrubValue(event)
            if(next!==undefined)setPreview(next)
          }}
          onPointerUp={event=>{
            if(scrub.current?.pointer!==event.pointerId)return
            const next=scrubValue(event)
            scrub.current=null
            setScrubbing(false)
            if(next!==undefined && next!==row.value)save(next)
            else setPreview(undefined)
          }}
          onLostPointerCapture={event=>{
            if(scrub.current?.pointer!==event.pointerId)return
            scrub.current=null
            setScrubbing(false)
            setPreview(undefined)
          }}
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
        min={sliderMin} max={sliderMax} step={step} value={[shown]} disabled={row.locked || sliderMin === sliderMax}
        data-testid={exposure ? "exposure-slider" : undefined}
        onPointerDown={() => {dragging.current=true; sequence.current++}}
        onValueChange={next => setPreview(next[0])}
        onValueCommit={next => save(next[0])}
        onPointerCancel={() => {dragging.current=false; setPreview(undefined)}}
        onLostPointerCapture={() => {
          if(dragging.current) setPreview(undefined)
          dragging.current=false
        }}>
        <Slider.Track className="relative h-1 flex-1 rounded bg-[var(--line)]">
          {!temp && row.name!=="Tint" && <>
            {sliderMin<0 && sliderMax>0 && <i aria-hidden="true" className="slider-zero" style={{left:`${zero}%`}}/>}
            <i aria-hidden="true" className="slider-offset"
              style={{left:`${Math.min(zero,current)}%`,width:`${Math.abs(current-zero)}%`}}/>
          </>}
          {Math.abs(delta) > 0.0001 && <i className="ai-position" style={{left:`${marker}%`}}/>}
        </Slider.Track>
        <Slider.Thumb className="slider-thumb" aria-valuetext={display(shown)} aria-label={label} />
      </Slider.Root>
      <span className="justify-between gap-2" data-testid={`delta-${row.name}`}>
        {invalid ? <span role="alert">Enter a number from {low} to {high}</span> :
          <><span>AI {display(row.predicted)}</span><span>{formatDelta(row.name, delta)}</span></>}
      </span>
    </div>
  )
})
