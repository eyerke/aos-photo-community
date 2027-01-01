import { usePhotoInspector, useWorkspaceView } from "../lib/photoWorkspace.ts"
import "../styles/darkroom.css"
import "../styles/inspection.css"
import {useExpressions} from "../cull/useExpressions.ts"
import {ExpressionStrip} from "../cull/Expressions.tsx"
import {comparePartner} from "../cull/compare.ts"
import {useComparePair, type ComparePair} from "../cull/useComparePair.ts"
import { useStripVisibility } from "../cull/useStripVisibility.tsx"
import {ProofSwitch} from "../cull/ProofReview.tsx"
import {useProofReview, type ProofReview} from "../cull/useProofReview.ts"
import {GroupRepair} from "../cull/GroupRepair.tsx"
import {PreparePreviews} from "../cull/PreparePreviews.tsx"
import {RenameOriginals} from "../cull/RenameOriginals.tsx"
import {CameraSync} from "../cull/CameraSync.tsx"
import { CullLearning } from "../cull/CullLearning.tsx"
import { ShortlistAlternatives } from "../cull/ShortlistAlternatives.tsx"
import { burstReceipt } from "../lib/burstChoices.ts"
import { PlanFirstCull, ShortlistSheet, type TargetGuide } from "../cull/ShortlistSheet.tsx"
import { RevealOriginal } from "../components/AppleTools.tsx"
import { Keywords } from "../components/Keywords.tsx"
import { PhotoJump } from "../cull/PhotoJump.tsx"
import {ReviewFilters} from "../cull/ReviewFilters.tsx"
import {ReviewDock} from "../cull/PhotoDecision.tsx"
import {usePhotoDecision, useAutoAdvance, useDecisionSession, type DecisionResult} from "../cull/usePhotoDecision.tsx"
import {filterSummary,type Refinement,FILTERS,checkEyes,useReviewState,matchingFrames,groupIndex,unpickedBursts} from "../cull/review.ts"
import { PanelDivider } from "../components/PanelDivider.tsx"
import { useLibraryPlace, readPreference, storePreference } from "../lib/library.ts"
import { Camera, FileImage, HardDriveDownload, GalleryVerticalEnd, ArrowLeftRight, Undo2, WandSparkles, SquareCheck, ListFilter, ArrowRight, ChevronLeft, ChevronRight, PanelRight, X, Search, SlidersHorizontal, ScanEye, Info, LayoutGrid, Columns2, GalleryHorizontal, Maximize2 } from "lucide-react"
import { createPortal } from "react-dom"
import { GridPeek } from "../cull/GridPeek.tsx"
import { CullScope } from "../cull/CullScope.tsx"
import { CullViewSlot, FrameFocus } from "../status.ts"
import { useContext, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { useLocation, useNavigate, useParams } from "react-router-dom"

import { JobProgress } from "../components/JobProgress.tsx"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import {
  CompareView,
  CullGrid,
  Filmstrip,
  InfoOverlay,
  ZoomStage,
  type OverlayBox,
} from "../cull/board.tsx"
import {mergeDecisions, decisionSummary, frameV2Meta, reviewLabel, useCullSelection, V2_STATE_META, type V2CullState} from "../cull/selection.ts"
import { BurstSurvey } from "../cull/BurstSurvey.tsx"
import { EyeZoomStrip } from "../cull/EyeZoomStrip.tsx"
import { cullCommand, type CullCommand, type CullPlace } from "../cull/keys.ts"
import { burstItems, eyeLabel, linkedBox, reviewFaces, sameBox, gridTarget, type ZoomMode } from "../cull/geometry.ts"
import { prefetchUrls } from "../cull/prefetch.ts"
import { copy } from "../copy.ts"
import { friendlyCamera } from "../lib/camera.ts"
import { ApiError, api, cancelJob, previewUrl, waitJob, type Frame, type Job } from "../lib/api.ts"
import { nativeAccelerator, typingTarget } from "../shortcuts.tsx"

function quantity(count: number, noun: string) {
  return `${count} ${noun}${count === 1 ? "" : "s"}`
}

export function CullPage() {
  const { shootId = "" } = useParams()
  // A Quick Open jump can keep this route mounted while changing shoots.
  // Never pair the new shoot's commands with the previous shoot's photos.
  return <CullWorkspace key={shootId} shootId={shootId}/>
}

function CullWorkspace({shootId}:{shootId:string}) {
  const navigate = useNavigate()
  const review = useReviewState(shootId)
  const [frames, setFrames] = useState<Frame[] | null>(null)
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>(review?.filter ?? "all")
  const [v2Filter, setV2Filter] = useState<"all" | V2CullState>(review?.v2Filter ?? "all")
  const [infantMode, setInfantMode] = useState(review?.infantMode ?? false)
  const [abCompareOpen, setAbCompareOpen] = useState(false)
  const [scoringOpen, setScoringOpen] = useState(false)
  const [sensitivity, setSensitivity] = useState(0.25)
  const [keepers, setKeepers] = useState(1)
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [undoOpen, setUndoOpen] = useState(false)
  const [undoBusy, setUndoBusy] = useState(false)
  const [undoError, setUndoError] = useState("")
  const undoPending = useRef(false)
  const session = useDecisionSession()
  const [lastDecision,setLastDecision] = useState<{id:string;token:string;message:string}>()
  const [decisionBusy,setDecisionBusy] = useState(false)
  const decisions = useRef(Promise.resolve())
  const [toast, setToast] = useState<string | null>(null)
  useEffect(()=>{
    if (!toast) return
    const timer = window.setTimeout(()=>setToast(null),5000)
    return ()=>window.clearTimeout(timer)
  },[toast])
  const [shootName, setShootName] = useState("This shoot")
  const [importedAt, setImportedAt] = useState<string | null>(null)
  const [learningOpen, showLearning] = useState(false)
  const [alternativesOpen, showAlternatives] = useState(false)
  const [targetGuide, setTargetGuide] = useState<TargetGuide>()
  const [firstTarget,setFirstTarget] = useState<{count:number;percent:boolean}>()
  const [targetsOpen, setTargetsOpen] = useState(false)
  const [shortlistUndo,setShortlistUndo] = useState<string|null>(null)
  const [shortlistSettings, setShortlistSettings] = useState({exact:true, avoidBlinks:false,spread:false})
  const [applying, setApplying] = useState(false)
  const [topNote, setTopNote] = useState<string | null>(null)
  const slot=useContext(CullViewSlot)
  const [wide,setWide]=useState(()=>window.matchMedia("(min-width: 900px)").matches)
  useEffect(()=>{
    const media=window.matchMedia("(min-width: 900px)")
    const update=()=>setWide(media.matches)
    media.addEventListener("change",update)
    update()
    return ()=>media.removeEventListener("change",update)
  },[])
  const search = useRef<HTMLInputElement>(null)
  const gridSize = useRef({columns:1,pageRows:1,rowsAbove:1})
  const [query, setQuery] = useState(review?.query ?? "")
  const [refine,setRefine] = useState<Refinement>(review?.refine ?? {})
  const [filtersOpen,setFiltersOpen] = useState(false)
  const summary = filterSummary(refine)
  const refineButton=useRef<HTMLButtonElement>(null)
  function changeRefinement(next:Refinement) {
    if (next.noBurstPick && !refine.noBurstPick) {
      if (filter==="keepers") setFilter("all")
      if (v2Filter==="picked") setV2Filter("all")
    }
    setRefine(next)
  }
  function changeFlag(next:typeof filter) {
    if (next==="keepers") setRefine(current=>current.noBurstPick ? {...current,noBurstPick:false} : current)
    setV2Filter("all")
    setFilter(next)
  }
  function clearFilters() {
    setQuery("")
    setFilter("all")
    setV2Filter("all")
    setRefine({})
  }
  const [pictures,setPictures]=useState(()=>readPreference("studio-cull-pictures")==="true")
  const [columns, setColumns] = useState(() => {
    const saved=Number(readPreference("studio-grid-columns"))
    return review?.columns ?? (Number.isInteger(saved) && saved>=2 && saved<=12 ? saved :
      window.innerWidth<640 ? 2 : Math.max(3,Math.min(7,Math.round(window.innerWidth/290))))
  })
  // Window size determines the initial density until the photographer changes it.
  const [automaticDensity,setAutomaticDensity]=useState(()=>!readPreference("studio-grid-columns"))
  const previousColumns=useRef(columns)
  useEffect(()=>{
    if(previousColumns.current!==columns){
      setAutomaticDensity(false)
      storePreference("studio-grid-columns",String(columns))
    }
    previousColumns.current=columns
  },[columns])
  const [stacking, setStacking] = useState(false)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [selectedIds, setSelectedIds] = useCullSelection(shootId)
  const [selectionMode,setSelectionMode] = useState(!!review?.batch && !review.workflow)
  const [focusId, setFocusId] = useState(() => new URLSearchParams(window.location.search).get("focus"))
  const shareFocus = useContext(FrameFocus)
  const [view, setView] = useState<"grid" | "survey" | "compare">("grid")
  const [eyeZoomOn, setEyeZoomOn] = useState(false)
  const [surveyLayout, setSurveyLayout] = useState<"2up" | "4up">("2up")
  const [info, setInfo] = useState(false)
  const [autoAdvance, setAutoAdvance] = useState(review?.autoAdvance ?? false)
  const [zoomMode, setZoomMode] = useState<ZoomMode>("fit")
  const [customZoom, setCustomZoom] = useState({ scale: 1, x: .5, y: .5 })
  const [zoomToken, setZoomToken] = useState(0)
  const [nudge, setNudge] = useState<{ factor: number; id: number } | null>(null)
  const [compareHint, setCompareHint] = useState<"batch" | "grid" | null>(null)
  const [blinkNote, setBlinkNote] = useState<string | null>(null)
  const [blinkfixOn, setBlinkfixOn] = useState(false)
  const [preparation, setPreparation] = useState<{photos:Frame[];scope:string}>()
  const [renameOpen,setRenameOpen]=useState(false)
  const [clockOpen,setClockOpen]=useState(false)
  const [moreOpen, setMoreOpen] = useState(false)

  useEffect(() => {
    void api<{ name?: string; last_ingest_at?: string }>(`/shoots/${shootId}`)
      .then((shoot) => {
        if (shoot.name) setShootName(shoot.name)
        if (shoot.last_ingest_at) setImportedAt(shoot.last_ingest_at)
      })
      .catch(() => undefined)
  }, [shootId])

  const load = useCallback((signal?: AbortSignal) => {
    return api<{ frames: Frame[]; shortlist_undo?:string|null; shortlist_target?:TargetGuide }>(`/shoots/${shootId}/frames?review=true`, {signal}).then(payload => {
      if (!signal?.aborted) {
        setFrames(payload.frames)
        setShortlistUndo(payload.shortlist_undo??null)
        setTargetGuide(payload.shortlist_target)
      }
    })
  }, [shootId])

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal).catch((err: Error) => !controller.signal.aborted && setError(err.message))
    return () => controller.abort()
  }, [load])

  useEffect(()=>{
    const refresh=(event:Event)=>{if((event as CustomEvent).detail?.shoot===shootId)void load().catch((err:Error)=>setError(err.message))}
    window.addEventListener("studio:flags",refresh)
    return ()=>window.removeEventListener("studio:flags",refresh)
  },[load,shootId])

  async function runCull() {
    if(decisionBusy || undoOpen || undoPending.current || job) return
    setLastDecision(undefined)
    setError(null)
    setTopNote(null)
    try {
      const created = await api<{ job_id: string }>(`/shoots/${shootId}/cull`, {
        method: "POST",
        body: JSON.stringify({ sensitivity, keepers_per_group: keepers }),
      })
      const done = await waitJob(created.job_id, setJob)
      const result = done.result as { frames: number; keepers: number; rejects: number; review: number }
      setToast(`${result.keepers} flagged · ${result.rejects} rejected · ${result.review} to review`)
      await load()
      return true
    } catch (err) {
      const message = err instanceof Error ? err.message : copy["E-CUL-01"]
      if (message !== "Cancelled") setError(message)
    } finally {
      setJob(null)
    }
  }

  const groupLookup = useMemo(() => groupIndex(frames ?? []), [frames])

  const missingBursts = useMemo(()=>unpickedBursts(groupLookup),[groupLookup])
  const pool = useMemo(()=>matchingFrames(frames ?? [],groupLookup,{
    refine,query,filter:"all",v2Filter:"all",infantMode
  },missingBursts),[frames,groupLookup,refine,query,infantMode,missingBursts])
  const counts = useMemo(() => {
    const keep = frames?.filter(frame=>frame.pick===1).length ?? 0
    const v2: Record<V2CullState, number> = { picked: 0, extra: 0, mine: 0, look: 0, not: 0, rej: 0 }
    let picks=0, rejects=0, five=0, eyes=0
    for (const frame of pool) {
      if (frame.pick===1) picks++
      if (frame.pick===-1) rejects++
      if (frame.rating===5) five++
      if (checkEyes(frame)) eyes++
      const g = groupLookup.get(frame.group_id || frame.id) || [frame]
      const st = frameV2Meta(frame, g, infantMode).state
      v2[st] += 1
    }
    return { keep, v2, picks, rejects, five, eyes }
  }, [frames, pool, groupLookup, infantMode])

  const cameras = useMemo(() => {
    const names = new Set<string>()
    for (const frame of frames || []) {
      const name = friendlyCamera(frame.camera)
      if (name) names.add(name)
    }
    return [...names]
  }, [frames])

  const culled = frames?.some((frame) => frame.cull_score != null) ?? false
  const allowUndo = culled && !job && !decisionBusy && !applying && !undoBusy
  function requestUndo() {
    if (!allowUndo || undoOpen) return
    setUndoError("")
    setMoreOpen(false)
    setUndoOpen(true)
  }

  async function undoCull() {
    if (!allowUndo || undoPending.current) return
    undoPending.current = true
    setUndoBusy(true)
    setUndoError("")
    try {
      await api(`/shoots/${shootId}/undo-cull`, {method:"POST"})
      setLastDecision(undefined)
      setTopNote(null)
      setShortlistUndo(null)
      setBlinkNote(null)
      freezeReview(undefined)
      clearFilters()
      setUndoOpen(false)
      setToast(copy["TS-CUL-01"])
      await load().catch(()=>setToast("Cull cleared. Reopen the shoot to refresh the grid."))
    } catch (err) {
      setUndoError(err instanceof Error ? err.message : "Couldn’t undo the cull. Check this shoot and retry.")
    } finally {
      undoPending.current = false
      setUndoBusy(false)
    }
  }

  const [reviewSet,freezeReview] = useState<Set<string>>()
  const filtered = useMemo(
    () => filter==="all" && v2Filter==="all" ? pool : matchingFrames(pool, groupLookup, { query:"", filter, v2Filter, infantMode }),
    [pool, filter, v2Filter, groupLookup, infantMode],
  )

  const criteria = JSON.stringify([shootId,query,filter,v2Filter,infantMode,summary])
  const [lastCriteria,setLastCriteria] = useState(criteria)
  if (criteria !== lastCriteria) {
    setLastCriteria(criteria)
    setView("grid")
  }
  const visible = useMemo(()=>view!=="grid" && reviewSet
    ? (frames??[]).filter(item=>reviewSet.has(item.id)) : filtered,[frames,filtered,view,reviewSet])

  const groups = useMemo(()=>[...groupLookup.entries()].filter(([,members])=>members.length>1),[groupLookup])

  const closeCallPair = useMemo(() => {
    for (const [, members] of groups) {
      if (members.length >= 2) {
        const sorted = [...members].sort((a, b) => (b.cull_score ?? -Infinity) - (a.cull_score ?? -Infinity))
        return [sorted[0], sorted[1]] as const
      }
    }
    return null
  }, [groups])

  const selected = useMemo(() => new Set(selectedIds), [selectedIds])
  const pair = useComparePair(view==="compare",visible,selected,setSelectedIds,setFocusId)
  const selecting = view==="grid" && selectionMode
  const chosenIds = useMemo(()=>visible.filter(f=>selected.has(f.id)).map(f=>f.id),[visible,selected])
  const comparisonReady = chosenIds.length>=2 && chosenIds.length<=4
  const compareNote = compareHint==="batch" ? "Select 2 to 4 visible photos to compare." :
    compareHint==="grid" ? "Select 2 to 4 photos with ⌘-click or Shift-click, then press C." : null
  if (compareHint && (comparisonReady || selecting!==(compareHint==="batch"))) setCompareHint(null)
  const hiddenCount = Math.max(0,selected.size-chosenIds.length)
  const stacked = view==="grid" && stacking && !selecting
  const gridItems = useMemo(()=>burstItems(visible,expanded,stacked),[visible,expanded,stacked])
  const navigation = useMemo(()=>stacked
    ? gridItems.map(item=>item.kind==="stack"?item.frames[0]:item.frame)
    : visible,[gridItems,stacked,visible])
  const current = visible.find(frame=>frame.id===focusId)
  const collapsed = stacked && current?.group_id && !expanded.has(current.group_id)
  const activeId = (collapsed ? navigation.find(frame=>frame.group_id===current.group_id) : current)?.id ?? navigation[0]?.id ?? null
  const activeIndex = navigation.findIndex(frame=>frame.id===activeId)
  const activeItem = gridItems[activeIndex]
  function toggleStack(groupId:string) {
    const cover=visible.find(frame=>frame.group_id===groupId)
    if(cover) setFocusId(cover.id)
    setExpanded(previous=>{
      const next=new Set(previous)
      if(next.has(groupId)) next.delete(groupId)
      else next.add(groupId)
      return next
    })
  }
  const criteriaState = useMemo(()=>({shootId,filter,v2Filter,columns,query,infantMode,autoAdvance,refine}),
    [shootId,filter,v2Filter,columns,query,infantMode,autoAdvance,refine])
  const editTarget = selecting && chosenIds.length && (!activeId || !selected.has(activeId)) ? chosenIds[0] : activeId
  const editReview = useMemo(()=>selecting ? {...criteriaState,batch:chosenIds} : criteriaState,
    [selecting,chosenIds,criteriaState])
  // Use only visible, editable picks. Preserve the source filters for Back to Cull.
  const pickBatch = useMemo(()=>filtered.filter(f=>f.pick===1 && !f.preview_only).map(f=>f.id),[filtered])
  const editingPicks = view==="grid" && filter==="keepers"
  function editPicks() {
    if (!pickBatch.length || decisionBusy || job || applying) return
    const target = activeId && pickBatch.includes(activeId) ? activeId : pickBatch[0]
    navigate(`/shoots/${shootId}/edit/${target}`,{state:{
      review:{...criteriaState,workflow:"picks",batch:pickBatch},
    }})
  }
  function editSelection() {
    if (!editTarget || (selecting && (!chosenIds.length || job || decisionBusy))) return
    const targetReview = view==="survey" ? {...criteriaState,batch:[editTarget]} : editReview
    navigate(`/shoots/${shootId}/edit/${editTarget}`,{state:{review:targetReview}})
  }
  function selectVisible(all:boolean) {
    setSelectionMode(true)
    if(all) setSelectedIds([...new Set([...selectedIds,...visible.map(f=>f.id)])])
    else {
      const shown = new Set(chosenIds)
      setSelectedIds(selectedIds.filter(id=>!shown.has(id)))
    }
  }
  useEffect(() => {
    shareFocus({id:editTarget,review:editReview})
    return () => shareFocus(null)
  }, [editTarget,shareFocus,editReview])
  const focused = visible.find((frame) => frame.id === activeId) || null
  const eyeSwap = useEyeSwap(shootId, focused, frames, decisionBusy || job?.status === "running", setBlinkNote,
    (before, after) => setFrames(current=>current && mergeSwap(current, before, after)))
  const focus = useFaceFocus(focused,zoomMode,setZoomMode)
  const focusedGroup = focused ? groupLookup.get(focused.group_id || focused.id) || [focused] : []
  const focusedV2 = focused ? frameV2Meta(focused, focusedGroup, infantMode) : null

  const reviewCount = (frames || []).filter((frame) => frame.label === "Yellow").length

  useEffect(() => {
    void api<{ blinkfix_enabled?: boolean }>("/settings").then((payload) => setBlinkfixOn(Boolean(payload.blinkfix_enabled)))
  }, [])

  useLayoutEffect(() => {
    function onShortcut(event: Event) {
      const name = (event as CustomEvent<string>).detail
      if (name === "run-cull") void runCull()
      if (name === "undo-ingest") requestUndo()
      if (name.startsWith("filter-")) setV2Filter("all")
      if (name === "filter-all") clearFilters()
      if (name === "filter-keepers") changeFlag("keepers")
      if (name === "filter-rejects") setFilter("rejects")
      if (name === "loupe-toggle") openLoupe(focused?.id)
    }
    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing) return
      if (typingTarget(event.target) || document.querySelector('[role="dialog"]')) return
      if (view==="grid" && (event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && ["a","d"].includes(event.key.toLowerCase())) {
        event.preventDefault()
        if (!event.repeat) selectVisible(event.key.toLowerCase()==="a")
        return
      }
      if (selecting && event.code==="Space" && event.target===document.body && activeId) {
        event.preventDefault()
        if (!event.repeat) toggleSelected(activeId)
        return
      }
      if (selecting && event.key==="Escape") {
        event.preventDefault()
        setSelectionMode(false)
        return
      }
      if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase()==="z" && lastDecision && (view==="grid" || view==="compare")) {
        event.preventDefault()
        if(!event.repeat) undoDecision()
        return
      }
      if (event.target instanceof Element && event.target.closest("button, .tile-controls") && (event.key==="Enter" || event.code==="Space")) return
      if (view==="grid" && !event.altKey && !event.shiftKey && activeIndex>=0
          && (event.target===document.body || (event.target instanceof Element && event.target.closest('[role="grid"]')))) {
        const whole=event.ctrlKey || event.metaKey
        if (!whole || event.key==="Home" || event.key==="End") {
          const {columns,pageRows,rowsAbove}=gridSize.current
          const index=gridTarget(event.key,activeIndex,navigation.length,columns,event.key==="PageUp" ? rowsAbove : pageRows,whole)
          if(index!==null) {
            event.preventDefault()
            setFocusId(navigation[index].id)
            return
          }
        }
        if(!whole && event.key==="Escape" && stacked && focused?.group_id && expanded.has(focused.group_id)
          && event.target instanceof Element && event.target.closest('[role="grid"]')) {
          event.preventDefault()
          toggleStack(focused.group_id)
          return
        }
      }
      if (nativeAccelerator(event)) return
      if (event.metaKey && event.shiftKey) return
      if (!event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey && (event.key === "d" || event.key === "D")) {
        event.preventDefault()
        editSelection()
        return
      }
      if (event.shiftKey && !event.metaKey && !event.ctrlKey && !event.altKey && (event.key === "S" || event.key === "s")) {
        event.preventDefault()
        if (!event.repeat) void eyeSwap.swap()
        return
      }
      if (!event.altKey && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        if (event.key === "/" && search.current) {
          event.preventDefault()
          search.current.select()
          return
        }
        if (event.key === "Enter" && event.target === document.body && focused) {
          event.preventDefault()
          if(activeItem?.kind==="stack") toggleStack(activeItem.groupId)
          else openLoupe(focused.id)
          return
        }
      }
      const place: CullPlace = view === "grid" ? "grid" : "compare"
      const command = cullCommand(
        { key: event.key, code: event.code, meta: event.metaKey, ctrl: event.ctrlKey, alt: event.altKey, shift: event.shiftKey },
        place,
      )
      if (!command || command.type === "loupe") return
      event.preventDefault()
      if (event.key==="Escape" && zoomMode==="face" && view!=="survey") {
        setZoomMode("fit")
        return
      }
      if (event.repeat && ["pick","reject","unflag","rate","label","pin","swap"].includes(command.type)) return
      runCommand(command)
    }
    window.addEventListener("aos-shortcut", onShortcut)
    window.addEventListener("keydown", onKey)
    return () => {
      window.removeEventListener("aos-shortcut", onShortcut)
      window.removeEventListener("keydown", onKey)
    }
  })

  function openLoupe(id?: string | null, inspect=false) {
    const target = selecting && chosenIds.length ? editTarget : id ?? activeId
    if (target && visible.some(frame=>frame.id===target)) navigate(`/shoots/${shootId}/loupe/${target}`, {
      state: {review:selecting && chosenIds.length ? editReview : criteriaState, inspect}
    })
  }

  function moveFocus(delta: number) {
    if (visible.length === 0) return
    if (pair.referenceId) return pair.move(delta)
    const pool = view==="compare" ? pair.frames : navigation
    const index = Math.max(0, pool.findIndex(f=>f.id===activeId))
    const next = pool[Math.min(pool.length - 1, Math.max(0, index + delta))]
    if (next) setFocusId(next.id)
  }

  function stepGroup(direction: 1 | -1) {
    if (!focused) return
    const pool = direction > 0 ? navigation.slice(activeIndex + 1) : navigation.slice(0, activeIndex).reverse()
    const next = pool.find((item) => item.group_id !== focused.group_id) || pool[0]
    if (next) setFocusId(next.id)
  }

  function toggleSelected(id: string) {
    if (view==="grid") setSelectionMode(true)
    setFocusId(id)
    setSelectedIds((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]))
  }

  function shiftSelect(id: string) {
    const ids = visible.map((frame) => frame.id)
    const anchor = focused && ids.includes(focused.id) ? focused.id : ids[0]
    const start = ids.indexOf(anchor)
    const end = ids.indexOf(id)
    if (start < 0 || end < 0) return
    const [lo, hi] = start < end ? [start, end] : [end, start]
    setSelectionMode(true)
    const shown = new Set(ids)
    setSelectedIds(previous=>[...previous.filter(id=>!shown.has(id)),...ids.slice(lo, hi + 1)])
    setFocusId(id)
  }

  // Undo normally returns to the rated photo. A pinned comparison can
  // replace it before the response arrives. Never focus an offscreen frame.
  const comparedIds=useRef<string[]|null>(null)
  useLayoutEffect(()=>{
    comparedIds.current=view==="compare" ? pair.frames.map(item=>item.id) : null
  })
  const afterGridDecision=useAutoAdvance(activeId,autoAdvance,view==="compare" ? "compare:"+pair.referenceId : navigation)
  function flagFrame(id:string, body:{pick?:number;rating?:number;label?:string;undo?:string}, advance:boolean, success?:string) {
    if(job) return
    setDecisionBusy(true)
    const onSaved=afterGridDecision(()=>{if(advance) moveFocus(1)})
    const write = decisions.current.then(async()=>{
      try {
        const {frame,token,next_undo} = await api<DecisionResult>(`/shoots/${shootId}/review-decision`, {
          method:"POST",body:JSON.stringify({frame_id:id,review_session:session,...body})
        })
        setFrames(current=>current && mergeDecisions(current,[frame]))
        const action = body.undo ? "Restored" : body.pick===1 ? "Flagged" : body.pick===-1 ? "Rejected" :
          body.pick===0 ? "Unflagged" : body.rating ? body.rating+" ★" : body.rating===0 ? "Rating cleared" : body.label || "Label cleared"
        const message = success || action+" · "+frame.filename
        setLastDecision(token ? {id,token,message} : next_undo ? {...next_undo,message} : undefined)
        setToast(message)
        if(body.undo) {
          if(!comparedIds.current || comparedIds.current.includes(id)) setFocusId(id)
        }
        else onSaved()
      } catch(err) {
        setToast(err instanceof Error ? err.message : "Couldn’t save the decision. Try again.")
        if(body.undo) {
          setLastDecision(undefined)
          await load().catch(()=>setToast("Couldn’t refresh decisions. Reopen this shoot."))
        }
      }
    })
    decisions.current = write
    void write.finally(()=>{if(decisions.current===write) setDecisionBusy(false)})
  }

  function undoDecision() {
    if(!lastDecision || decisionBusy || job) return
    setMoreOpen(false)
    flagFrame(lastDecision.id,{undo:lastDecision.token},false)
  }

  function runCommand(command: CullCommand) {
    if (!frames && (command.type === "compare" || command.type === "survey")) return
    if (command.type === "swap") return pair.swap()
    if (command.type === "pin") {
      if(activeId) pair.toggle(activeId)
      return
    }
    if (command.type === "columns") {
      setColumns((current) => Math.min(12, Math.max(2, current + command.delta)))
      return
    }
    if (command.type === "grid") {
      setView("grid")
      return
    }
    if (command.type === "survey") {
      const chosen = visible.filter(f=>selected.has(f.id))
      if(view!=="survey" && chosen.length>=2 && !selected.has(focused?.id??"")) setFocusId(chosen[0].id)
      freezeReview(new Set(visible.map(f=>f.id)))
      setView((current) => (current === "survey" ? "grid" : "survey"))
      setCompareHint(null)
      return
    }
    if (command.type === "compare") {
      let chosen = visible.filter((frame) => selected.has(frame.id))
      if (view === "compare") {
        setView("grid")
        return
      }
      if (!selecting && chosen.length < 2 && focused) {
        const index = visible.findIndex((frame) => frame.id === focused.id)
        const pair = [focused, comparePartner(visible,index,eyeSwap.alternate)].filter(Boolean) as Frame[]
        if (pair.length >= 2) {
          chosen = pair
          const shown = new Set(visible.map(f=>f.id))
          setSelectedIds(ids=>[...ids.filter(id=>!shown.has(id)), ...pair.map(frame=>frame.id)])
        }
      }
      if (chosen.length < 2 || chosen.length > 4) {
        setCompareHint(selecting ? "batch" : "grid")
        return
      }
      setCompareHint(null)
      freezeReview(new Set(visible.map(f=>f.id)))
      if (!chosen.some(f=>f.id===activeId)) setFocusId(chosen[0].id)
      setView("compare")
      setZoomMode("fit")
      return
    }
    if (command.type === "info") {
      setInfo((current) => !current)
      return
    }
    if (command.type === "auto-advance") {
      setAutoAdvance((current) => !current)
      return
    }
    if (command.type === "next") return moveFocus(1)
    if (command.type === "prev") return moveFocus(-1)
    if (pair.referenceId && (command.type === "next-group" || command.type === "prev-group"))
      return pair.jumpBurst(command.type === "next-group" ? 1 : -1)
    if (command.type === "next-group") return view==="compare"?moveFocus(1):stepGroup(1)
    if (command.type === "prev-group") return view==="compare"?moveFocus(-1):stepGroup(-1)
    if (command.type === "zoom") {
      setZoomToken((current) => current + 1)
      return
    }
    if (command.type === "face-focus") {
      if (view==="grid" && focus.faces.length) openLoupe(focused?.id,true)
      else if(view!=="survey") focus.step(command.reverse)
      return
    }
    if (command.type === "zoom-by") {
      setNudge({ factor: command.factor, id: Date.now() })
      return
    }
    if (command.type === "zoom-preset") {
      setZoomMode(command.preset)
      return
    }
    if (!focused) return
    if (activeItem?.kind==="stack") {
      toggleStack(activeItem.groupId)
      setToast("Burst expanded. Choose a photo before applying a decision.")
      return
    }
    if (command.type === "pick") void flagFrame(focused.id, { pick: 1 }, true)
    if (command.type === "reject") void flagFrame(focused.id, { pick: -1 }, true)
    if (command.type === "unflag") void flagFrame(focused.id, { pick: 0 }, true)
    if (command.type === "rate") void flagFrame(focused.id, { rating: command.stars }, true)
    if (command.type === "label") {
      const next = focused.label === command.color ? "" : command.color
      void flagFrame(focused.id, { label: next }, true)
    }
  }

  async function openTargets() {
    setMoreOpen(false)
    setFirstTarget(undefined)
    // Manual decisions update individual tiles between loads. Refresh the
    // guide too, so newly protected flags are included in its starting size.
    try {
      if(culled) await load()
      setTargetsOpen(true)
    } catch {
      setToast("Couldn’t refresh this shoot. Try opening Shortlist again.")
    }
  }
  async function prepareShortlist(value?:{count:number;percent:boolean}){
    setTargetsOpen(false)
    setFirstTarget(value)
    if(await runCull()){
      setShortlistSettings({exact:true,avoidBlinks:false,spread:false})
      setTargetsOpen(true)
    }
  }

  async function undoShortlist() {
    if(!shortlistUndo || applying || job || decisionBusy) return
    setApplying(true)
    try {
      const result=await api<{restored:number;skipped:number}>(`/shoots/${shootId}/shortlist/undo`,{
        method:"POST",body:JSON.stringify({token:shortlistUndo}),
      })
      setTargetsOpen(false)
      setShortlistUndo(null)
      setTopNote(null)
      setLastDecision(undefined)
      clearFilters()
      setToast(`Restored ${quantity(result.restored,"flag")}`+(result.skipped?` · ${result.skipped} newer decisions kept`:""))
    } catch(err) {
      setTargetsOpen(false)
      setError(err instanceof Error?err.message:"Couldn’t restore the shortlist.")
    } finally {
      await load().catch(()=>setError("Refresh this shoot to see the current flags."))
      setApplying(false)
    }
  }

  const modes = <div className="cull-modes" role="group" aria-label="Review view">
    <button aria-label="Grid" title="Grid (G)" aria-keyshortcuts="G" aria-pressed={view === "grid"} onClick={()=>setView("grid")}><LayoutGrid/><span>Grid</span></button>
    <button disabled={!focused} aria-label="Loupe" title="Loupe (E) · Hold Space for a quick preview" aria-keyshortcuts="E" onClick={()=>openLoupe(focused?.id)}><Maximize2/><span>Loupe</span></button>
    <button disabled={!frames || (selecting && !comparisonReady)} aria-label="Compare" title={selecting && !comparisonReady ? "Select 2 to 4 visible photos to compare" : "Compare (C)"} aria-keyshortcuts="C" data-testid="compare-toggle" aria-pressed={view === "compare"} onClick={()=>runCommand({type:"compare"})}><Columns2/><span>Compare</span></button>
    <button disabled={!frames} aria-label="Survey" title="Survey (N)" aria-keyshortcuts="N" data-testid="survey-toggle" aria-pressed={view === "survey"} onClick={()=>runCommand({type:"survey"})}><GalleryHorizontal/><span>Survey</span></button>
  </div>

  const display = view==="grid" && frames && !selecting && <div className="cull-layout" role="group" aria-label="Grid layout">
    <button className="cull-tool cull-pictures"
      aria-label="Photos only" aria-pressed={pictures}
      title={pictures?"Show filenames and ratings":"Photos only"}
      onClick={()=>{storePreference("studio-cull-pictures",String(!pictures));setPictures(!pictures)}}>
      <GalleryVerticalEnd size={16}/>
    </button>
    <label className="cull-size" title="Thumbnail size">
      <LayoutGrid size={12}/><input aria-label="Thumbnail size" type="range" min={2} max={12} value={14-columns} onChange={e=>setColumns(14-Number(e.target.value))}/><LayoutGrid size={17}/>
    </label>
  </div>

  return (
    <div className="cull-workspace flex h-full min-h-0 flex-col overflow-hidden" data-view={view}>
      <div className="studio-cullbar cull-strip" role="group" aria-label="Culling tools" data-mode={view}>
        {slot && wide ? createPortal(<>{modes}{display}</>,slot) : modes}
        {view!=="compare" && frames && <div className="cull-browse">
          <CullScope filter={filter} state={v2Filter} culled={!!culled} counts={counts}
            total={pool.length} visible={filtered.length} onFlag={changeFlag}
            onState={id=>{
              if(id==="picked" && refine.noBurstPick) setRefine({...refine,noBurstPick:false})
              setV2Filter(id)
              setFilter("all")
            }}/>
          {!culled && <span className={counts.keep ? "sr-only" : "manual-review"} data-testid="cull-empty" title={copy["EM-CUL-01"]}>Manual review<span className="sr-only">{copy["EM-CUL-01"]}</span></span>}
          <div className="cull-find">
            <Search size={14} />
            <input ref={search} type="search" aria-keyshortcuts="/" title="Find a photo (/)" aria-label="Find a photo" placeholder="Find a photo" value={query}
              onKeyDown={e=>{if(e.key==="Escape"){e.stopPropagation();e.preventDefault();setQuery("");e.currentTarget.blur()}}}
              onChange={e=>setQuery(e.currentTarget.value)} />
            {query ? <button aria-label="Clear search" onClick={()=>{setQuery("");search.current?.focus()}}><X size={14}/></button> : <kbd aria-hidden="true">/</kbd>}
          </div>
          {view==="grid" && <PhotoJump grid frames={navigation} position={activeIndex} visit={setFocusId}/>}
          <button ref={refineButton} className="cull-tool cull-filter" aria-label="Refine photos" aria-controls="review-refine"
            title={summary || "Filter by rating, color, warning or burst"} aria-expanded={filtersOpen} data-active={!!summary}
            onClick={()=>setFiltersOpen(open=>!open)}>
            <ListFilter size={15}/><span>{summary || "Filters"}</span>
            {summary && <b>{filtered.length}</b>}
          </button>
          {!filtersOpen && (summary || filter!=="all" || v2Filter!=="all") &&
            <button className="cull-tool cull-reset" title="Clear all filters" aria-label="Clear all filters"
              onClick={()=>{clearFilters();refineButton.current?.focus()}}><X size={14}/></button>}
          {!wide && display}
          {view==="grid" && !selecting && <button className="cull-tool cull-select" data-testid="select-photos" aria-label="Select photos"
            title="Select photos to compare or edit together"
            onClick={()=>setSelectionMode(true)}><SquareCheck size={15}/><span>Select</span></button>}
        </div>}
        {view==="compare" && <div className="comparison-bar">
          <CompareOrder pair={pair}/>
          <div className="compare-scale" role="group" aria-label="Comparison zoom">
            {(["fit","100","200"] as const).map(preset=><button type="button" key={preset}
              aria-pressed={zoomMode===preset} onClick={()=>setZoomMode(preset)}>
              {preset==="fit"?"Fit":preset+"%"}
            </button>)}
          </div>
          <FaceNavigator focus={focus} compare/>
        </div>}
        {!selecting && <div className="cull-commands">
          <button className="cull-tool" title="Cull options" aria-label="Cull options" aria-haspopup="dialog"
            data-testid="cull-more" onClick={e=>{e.currentTarget.focus();setMoreOpen(true)}}><SlidersHorizontal size={16}/></button>
          {view!=="compare" && culled && <Button size="sm" variant="outline" data-testid="select-top-n" disabled={!!job || decisionBusy || applying} onClick={openTargets} title="Choose a count, a percentage or a suggested size">Shortlist…</Button>}
          {view!=="compare" && !culled && <Button size="sm" data-testid="run-cull" disabled={!!job || decisionBusy}
            variant={view==="survey" || filtered.length!==frames?.length || pickBatch.length ? "outline" : "primary"}
            onClick={()=>void runCull()}>Run cull <small aria-hidden="true" className="opacity-80">Beta</small></Button>}
          {view!=="compare" && focused && (view==="survey" || (frames && filtered.length<frames.length)) &&
            <Button size="sm" variant="primary" data-testid="develop-current"
              disabled={!!job || decisionBusy || applying || (editingPicks && !pickBatch.length)}
              title={view==="survey" ? "Edit only "+focused.filename : "Edit filtered photos"}
              onClick={editingPicks ? editPicks : editSelection}>
              {view==="survey" ? "Edit photo" : "Edit "+(editingPicks ? pickBatch.length : filtered.length)} <ArrowRight size={14}/>
            </Button>}
          {view==="grid" && !!pickBatch.length && filtered.length===frames?.length &&
            <Button size="sm" variant="primary" data-testid="edit-picks" disabled={!!job || decisionBusy || applying}
              aria-label={`Edit ${quantity(pickBatch.length,"flagged photo")}`} onClick={editPicks}>Edit {pickBatch.length} flagged <ArrowRight size={14}/></Button>}
        </div>}
      </div>
        <div className="eye-tools empty:hidden" data-testid="cull-summary">
          {!selecting && frames && focused && (
            <BlinkControls
              frame={focused}
              eyeSwap={eyeSwap}
              shootId={shootId}
              enabled={blinkfixOn} onEnabled={()=>setBlinkfixOn(true)}
              onPatch={(id,patch)=>setFrames(current=>current && mergePatch(current,id,patch))}
              onNote={setBlinkNote}
            />
          )}
        </div>
      {preparation && <PreparePreviews shoot={shootId} name={shootName} {...preparation} close={()=>setPreparation(undefined)}
        review={()=>openLoupe(preparation.photos[0]?.id)}/>}
      {renameOpen && <RenameOriginals shoot={shootId} ids={filtered.map(f=>f.id)} close={()=>setRenameOpen(false)} refresh={load}/>}
      {clockOpen && frames && <CameraSync shoot={shootId} frames={frames} close={()=>setClockOpen(false)} refresh={load}/>}
      <Modal open={moreOpen} onOpenChange={setMoreOpen} title="Cull options" testId="cull-more-popover"
        footer={<div className="flex flex-wrap items-center gap-2">
          <Button size="sm" data-testid="undo-cull" disabled={!allowUndo} onClick={requestUndo}>Undo cull</Button>
          <Button size="sm" data-testid="cull-targets" disabled={!!job || decisionBusy || applying} onClick={openTargets} title="Choose a count, a percentage or a suggested size">Shortlist…</Button>
          <Button className="ml-auto" size="sm" variant="primary" onClick={()=>setMoreOpen(false)}>Done</Button>
        </div>}>
          <div className="cull-settings">
            <p className="text-xs" data-testid="cull-statusbar">{shootName} · {frames?.length} photos · {cameras.join(" + ")} {importedAt && new Date(importedAt).toLocaleDateString()}</p>
            <section>
              <h3>Review</h3>
            <div className="flex items-center justify-between"><span>Grid columns</span>
              <input aria-label="Grid columns" type="range" min="2" max="12" value={columns} onChange={e=>setColumns(Number(e.target.value))}/>
              <span data-testid="cull-columns">{columns}</span>
            </div>
            <button className="review-advance grid-advance" data-testid="auto-advance" aria-pressed={autoAdvance}
              title="Move to the next photo after a keyboard rating, flag or color label"
              onClick={()=>setAutoAdvance(current=>!current)}>
              Auto-advance after rating or flagging <kbd>Caps Lock</kbd><span/>
            </button>
            {view==="grid" && <div className="cull-display" role="group" aria-label="Photo details">
              <button aria-pressed={eyeZoomOn} data-testid="eye-zoom-toggle" onClick={()=>{setEyeZoomOn(v=>!v);setMoreOpen(false)}}><ScanEye size={16}/> Eye zoom</button>
              <button aria-pressed={info} data-testid="info-toggle" onClick={()=>{setInfo(v=>!v);setMoreOpen(false)}}><Info size={16}/> Photo info <kbd>I</kbd></button>
            </div>}
            <div className="cull-display">
          {closeCallPair && (
            <button
              type="button"
              data-testid="ab-compare-trigger"
              className="toolbar-btn"
              onClick={() => {setMoreOpen(false);setAbCompareOpen(true)}}
            >
              Compare a close pair
            </button>
          )}
              <Button size="sm" data-testid="stack-bursts" aria-pressed={stacking} variant={stacking ? "primary" : "outline"} onClick={() => setStacking((current) => !current)}>
                {stacking ? "Stacked" : "Stack bursts"}
              </Button>
              <button
                type="button"
                data-testid="infant-mode-toggle"
                className="toolbar-btn"
                aria-pressed={infantMode} data-active={infantMode ? "true" : "false"}
                onClick={() => setInfantMode((current) => !current)}
              >
                Infant review-only
              </button>
              <button
                type="button"
                data-testid="scoring-toggle"
                className="toolbar-btn"
                aria-pressed={scoringOpen} data-active={scoringOpen ? "true" : "false"}
                onClick={() => setScoringOpen((current) => !current)}
              >
                Why this photo
              </button>
            </div>
            </section>
            <section>
              <h3>Burst grouping</h3>
            <label className="mt-3 flex items-center justify-between gap-2 text-[12px] text-[var(--muted)]" title="Lower keeps a moment together. Higher splits sooner.">
              Grouping sensitivity
              <span className="flex items-center gap-2">
                <input data-testid="sensitivity" type="range" min={0} max={1} step={0.05} value={sensitivity} onChange={(event) => setSensitivity(Number(event.target.value))} />
                <span className="num w-8">{sensitivity.toFixed(2)}</span>
              </span>
            </label>
            <label className="mt-2 flex items-center justify-between gap-2 text-[12px] text-[var(--muted)]">
              Photos to flag per burst
              <input className="num w-12 rounded border border-[var(--line)] bg-transparent px-1 py-0.5" type="number" min={1} max={9} value={keepers} onChange={(event) => setKeepers(Number(event.target.value))} />
            </label>
              <div className="cull-grouping">
            <p className="text-xs text-[var(--muted)]">Exposure brackets and manual flags stay together.</p>
            {culled && <Button size="sm" data-testid="run-cull" disabled={!!job || decisionBusy}
              onClick={()=>{setMoreOpen(false);void runCull()}}>Re-cull</Button>}
              </div>
            </section>
            <section>
              <h3>Shoot tools</h3>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled={!!job||decisionBusy||applying} onClick={()=>{setMoreOpen(false);showLearning(true)}}>Learn from this cull…</Button>
              {culled && <Button size="sm" disabled={!!job||decisionBusy||applying} onClick={()=>{setMoreOpen(false);showAlternatives(true)}}>Compare shortlist alternatives</Button>}
              <Button size="sm" disabled={!!job||decisionBusy} onClick={()=>{setMoreOpen(false);setClockOpen(true)}}>Sync camera clocks</Button>
              <Button size="sm" disabled={!visible.length || !!job || decisionBusy} onClick={()=>{
                setMoreOpen(false)
                setPreparation({photos:visible,scope:visible.length===frames?.length?"Entire shoot":"Current review"})
              }}>Prepare previews…</Button>
              <Button size="sm" disabled={!!job||decisionBusy||selecting} onClick={()=>{setMoreOpen(false);setRenameOpen(true)}}>Rename originals…</Button>
            </div>
            {lastDecision && <Button disabled={decisionBusy || !!job} size="sm" onClick={undoDecision}>Undo last decision</Button>}
            {!culled && <p data-testid="undo-tooltip" className="text-xs">Nothing to undo since your last import.</p>}
            </section>
          </div>
      </Modal>
      {view!=="compare" && frames && filtersOpen && <ReviewFilters missingBursts={missingBursts.size} value={refine} change={changeRefinement} clear={clearFilters}
        close={()=>{setFiltersOpen(false);refineButton.current?.focus()}}
        count={filtered.length} total={frames.length}/>}
      {infantMode && (
        <div
          className="flex flex-wrap items-center justify-between gap-3 border-b border-[#D8A24A]/30 bg-[#D8A24A]/10 px-4 py-2 text-[12px]"
          data-testid="infant-review-banner"
        >
          <div>
            <span className="font-semibold text-[var(--warn)]">Infant shoot · review only</span>
            <span className="ml-2 text-[var(--ink)]">
              Studio—Y Photo never auto-culls infant shoots. Nothing is flagged, ranked or rejected for you. Every frame waits for your call.
            </span>
          </div>
          <span className="num text-[11px] text-[var(--warn)]">{frames?.length || 0} to review</span>
        </div>
      )}

      {scoringOpen && focused && focusedV2 && (
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--line)] bg-[var(--panel)] px-4 py-2.5 text-[12px]" data-testid="scoring-drawer">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold text-[var(--ink)]">{focused.filename}</span>
            <span className="rounded-full bg-[var(--accent-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-tint)]">
              {[...new Set([reviewLabel(focusedV2),focusedV2.reasonChip])].join(" · ")}
            </span>
            <span className="text-[var(--muted)]">
              Group rank <span className="num text-[var(--ink)]">{focusedV2.rankLabel}</span> · Eyes{" "}
              <span className="text-[var(--ink)]">{eyeLabel(focused)}</span> · Focus{" "}
              <span className="num text-[var(--ink)]">{focused.focus != null ? focused.focus.toFixed(2) : "Sharp"}</span>
            </span>
          </div>
          <span className="text-[11px] text-[var(--faint)]">Ranked inside burst · No global score threshold</span>
        </div>
      )}

      {abCompareOpen && closeCallPair && (
        <div className="border-b border-[#1F7A7A]/40 bg-[var(--accent-soft)] px-4 py-3 text-[12px]" data-testid="ab-compare-sheet">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-semibold text-[var(--ink)]">Which would you deliver?</span>
              <span className="ml-2 text-[var(--muted)]">Compare the top two frames in this group.</span>
            </div>
            <Button size="sm" onClick={() => setAbCompareOpen(false)}>
              Skip for now
            </Button>
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {closeCallPair.map((candidate, idx) => (
              <div key={candidate.id} className="flex items-center justify-between gap-3 rounded-lg border border-[var(--line)] bg-[var(--panel)] p-2.5">
                <div className="flex items-center gap-3">
                  <div className="h-16 w-16 shrink-0 overflow-hidden rounded">
                    <PhotoThumb src={previewUrl(candidate.id)} className="h-full w-full" />
                  </div>
                  <div>
                    <div className="font-medium text-[var(--ink)]">
                      Option {idx === 0 ? "A" : "B"} · {candidate.filename}
                    </div>
                    <div className="text-[11px] text-[var(--muted)]">
                      {eyeLabel(candidate)} · {candidate.blur ? "Soft" : "Sharp eyes"}
                    </div>
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="primary"
                  data-testid={`choose-option-${idx === 0 ? "a" : "b"}`}
                  onClick={() => {
                    void flagFrame(candidate.id, { pick: 1 }, false, `Flagged ${candidate.filename}.`)
                    setAbCompareOpen(false)
                  }}
                >
                  Keep {idx === 0 ? "A" : "B"}
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}

      {frames && (
        <>
        {blinkNote && (
          <p className="px-4 py-1 text-[12px] text-[var(--ink)]" role="status" data-testid="blink-note">
            {blinkNote}
          </p>
        )}

        </>
      )}
      {job && job.status === "running" && (
        <JobProgress
          job={job}
          testId="cull-progress"
          onCancel={() => {
            void cancelJob(job.id).catch(() => undefined)
          }}
        />
      )}
      {error && (
        <div className="mx-4 my-2 rounded-xl border border-[var(--line)] bg-[var(--panel)] p-4" role="alert" data-testid="cull-error">
          <p className="text-[13px] font-semibold">{copy["E-CUL-01"]}</p>
          <p className="mt-1 text-[12px] text-[var(--muted)]">{copy["E-CUL-01b"]}</p>
          <Button className="mt-3" onClick={() => void runCull()}>
            Try again
          </Button>
        </div>
      )}
      {topNote && (
        <p className="px-4 py-1 text-[12px] text-[var(--ink)]" data-testid="top-n-note">
          {topNote}
          {shortlistUndo && groups.length>0 && <button disabled={!!job||decisionBusy||applying} className="ml-3 underline" onClick={()=>showAlternatives(true)}>Compare alternatives</button>}
          {shortlistUndo && <button disabled={!!job||decisionBusy||applying} className="ml-3 underline" onClick={()=>void undoShortlist()}>Undo shortlist</button>}
          <button className="ml-3 underline" onClick={() => {setFilter("all");setV2Filter("all");setTopNote(null)}}>Show all</button>
          {reviewCount > 0 && <button className="ml-3 underline" onClick={() => {setFilter("review");setV2Filter("all")}}>Review flagged ({reviewCount})</button>}
        </p>
      )}
      {toast && (
        <p
          role="status" data-testid="cull-toast"
          className="fixed bottom-6 left-1/2 z-20 -translate-x-1/2 rounded-lg border border-[var(--line-strong)] bg-[var(--panel)] px-4 py-2 text-[13px] shadow-[0_8px_24px_rgba(0,0,0,0.4)]"
        >
          <span className="truncate">{toast}</span>
          {lastDecision?.message===toast && <button data-testid="undo-decision" disabled={decisionBusy || !!job} onClick={undoDecision}>Undo</button>}
        </p>
      )}

      {frames && (
        <>
          {compareNote && (
            <p className="px-4 py-1 text-[12px] text-[var(--ink)]" role="status" data-testid="compare-note">
              {compareNote}
            </p>
          )}
          {visible.length === 0 && <div className="grid-empty">
            <p>{refine.noBurstPick && !missingBursts.size ? (groups.length ? "Every burst has a flag." : "No bursts in this shoot.") : summary ? "No photos match these filters." : query.trim() ? "No matching filenames in this view." : copy["EM-CUL-02"]}</p>
            <Button size="sm" onClick={clearFilters}>Show all photos</Button>
          </div>}
          {focus.missing && !focus.anchor && (
            <p className="px-3 py-1 text-[12px] text-[var(--ink)]" data-testid="face-note">
              No face box on this frame.
            </p>
          )}
          {visible.length > 0 && view === "grid" && (
            <div className="relative min-h-0 flex-1" data-clean-grid={pictures}>
              {info && focused && <InfoOverlay frame={focused} />}
              <CullGrid
                pictures={pictures}
                picksOnly={filter==="keepers" || v2Filter==="mine" || v2Filter==="picked" || (pool.length>1 && counts.v2.picked===pool.length)}
                selecting={selecting}
                groupLookup={groupLookup}
                items={gridItems}
                frames={navigation}
                columns={columns}
                automaticDensity={automaticDensity}
                stacking={stacking && !selecting}
                expanded={expanded}
                selected={selected}
                focusId={focused?.id || null}
                infantMode={infantMode}
                onGridSize={(columns,pageRows,rowsAbove)=>{gridSize.current={columns,pageRows,rowsAbove}}}
                onDecision={(id,change)=>{setFocusId(id);flagFrame(id,change,false)}}
                decisionBusy={decisionBusy || !!job}
                onSelectFocus={setFocusId}
                onOpen={(id) => openLoupe(id)}
                onMeta={toggleSelected}
                onShift={shiftSelect}
                onToggleStack={toggleStack}
                onColumns={(delta) => setColumns((current) => Math.min(12, Math.max(2, current + delta)))}
              />
            </div>
          )}
          {visible.length > 0 && view === "compare" && (
            <CompareView
              faceSource={focus.anchor?.frame}
              activeId={activeId} onFocus={setFocusId}
              frames={pair.frames} pair={pair}
              candidateNav={<CandidateNav pair={pair} frames={visible}/>}
              mode={zoomMode}
              custom={customZoom}
              onCustom={setCustomZoom}
              onMode={setZoomMode}
              zoomToken={zoomToken}
              nudge={nudge}
              info={info}
              faceBox={focus.anchor?.box ?? focus.box}
            />
          )}
          {visible.length > 0 && view === "survey" && focused && (
            <div className="flex min-h-0 flex-1" data-testid="survey-view">
              <BurstSurvey
                shootId={shootId}
                frames={visible}
                activeId={focused.id}
                selectedIds={selectedIds}
                layout={surveyLayout}
                onLayout={setSurveyLayout}
                onFrames={updates=>setFrames(current=>current && mergeDecisions(current,updates))}
                onFocus={setFocusId}
              />
            </div>
          )}
          {selecting && <div className="selection-dock">
            <div className="selection-actions" data-testid="selection-actions" role="group" aria-label="Selected photos">
              <button className="end-selection" aria-label="Done" title="Leave selection mode (Esc)"
                onClick={()=>setSelectionMode(false)}><X size={15}/></button>
              <output aria-live="polite">
                <strong>{chosenIds.length ? chosenIds.length+" selected" : "Select photos"}</strong>
                {hiddenCount>0 && <span title="Hidden photos are excluded from editing">{hiddenCount} hidden</span>}
              </output>
              <button title="Select all visible photos (⌘A)" aria-label="Select all visible photos" disabled={!visible.length || chosenIds.length===visible.length}
                onClick={()=>selectVisible(true)}>Select all</button>
              <button title="Deselect visible photos (⌘D)" aria-label="Deselect visible photos" disabled={!chosenIds.length}
                onClick={()=>selectVisible(false)}>Clear</button>
              <button className="compare-selection" disabled={!comparisonReady}
                title={comparisonReady ? "Compare selected photos (C)" : "Select 2 to 4 visible photos to compare"} aria-label="Compare selected photos"
                onClick={()=>runCommand({type:"compare"})}><Columns2 size={16}/><span>Compare</span></button>
              <button className="preview-launch" title="Prepare previews for offline review" aria-label="Prepare previews" disabled={!chosenIds.length || !!job || decisionBusy}
                onClick={()=>setPreparation({photos:visible.filter(f=>selected.has(f.id)),scope:"Visible selection"})}>
                <HardDriveDownload size={16}/><span>Previews</span>
              </button>
              <Keywords shoot={shootId} ids={chosenIds} hidden={hiddenCount} disabled={!!job||decisionBusy}/>
              <Button size="sm" variant="primary" data-testid="edit-selection" disabled={!chosenIds.length || !!job || decisionBusy}
                onClick={editSelection}>Edit{chosenIds.length>0 && " "+chosenIds.length}<ArrowRight size={14}/></Button>
            </div>
          </div>}
          {focused && (view==="compare" || (view==="grid" && !selecting && activeItem?.kind!=="stack")) && (
            <div className="grid-decisions">
              <ReviewDock frame={focused} auto={autoAdvance} toggleAuto={()=>setAutoAdvance(v=>!v)}
                flag={body=>flagFrame(focused.id,body,true)}
                decision={{pending:decisionBusy?1:0, undo:undoDecision, last:lastDecision}}
                disabled={!!job || decisionBusy || applying}
                navigation={view==="grid" ? {index:activeIndex,count:navigation.length,move:moveFocus} : undefined}/>
            </div>
          )}
          {focused && view==="grid" && !selecting && activeItem?.kind!=="stack" &&
            <GridPeek frame={focused} position={activeIndex+1} total={navigation.length} open={openLoupe}/>}
          {eyeZoomOn && focused && view === "grid" && (
            <div className="border-t border-[var(--line)] p-2">
              <EyeZoomStrip frameId={focused.id} compact capture={!!focused.blink_patch} />
            </div>
          )}
          {(view === "compare" || view === "survey") && visible.length > 0 && (
            <Filmstrip
              frames={visible}
              activeId={focused?.id || visible[0].id}
              selected={selected}
              referenceId={pair.referenceId}
              onOpen={id=>{if(pair.referenceId) return pair.visit(id);if(view==="compare" && !selected.has(id)) setView("grid");setFocusId(id)}}
              onMeta={id=>{if(view==="compare") setView("grid");toggleSelected(id)}}
            />
          )}
        </>
      )}

      {learningOpen && <CullLearning key={shootId} sid={shootId} shoot={shootName} close={()=>showLearning(false)}/>}
      {alternativesOpen && <ShortlistAlternatives key={shootId} sid={shootId} name={shootName}
        close={()=>showAlternatives(false)}
        applied={result=>{
          showAlternatives(false)
          setShortlistUndo(result.undo)
          setLastDecision(undefined)
          setTopNote(burstReceipt(result))
          void load().catch(()=>setError("Flags saved. Refresh the shoot to see them."))
        }}/>}
      {targetsOpen && frames && !culled && <PlanFirstCull
        total={frames.length} shootName={shootName} close={()=>setTargetsOpen(false)}
        start={value=>void prepareShortlist(value)}/>}
      {targetsOpen && frames && culled && <ShortlistSheet
        key={shootId} shootId={shootId} shootName={shootName} frames={frames}
        guide={targetGuide} initial={{count: targetGuide?.suggested ?? counts.keep, ...shortlistSettings, ...firstTarget}}
        remember={setShortlistSettings} busy={setApplying} blocked={decisionBusy || !!job || applying}
        undoShortlist={shortlistUndo ? undoShortlist : undefined} reload={load}
        close={() => setTargetsOpen(false)}
        applied={(result) => {
          setShortlistUndo(result.undo ?? shortlistUndo)
          setLastDecision(undefined)
          setTargetsOpen(false)
          setTopNote(`${quantity(result.selected,"flagged photo")} across ${quantity(result.scenes,"scene")} · ${quantity(result.locked,"locked flag")} preserved`)
          clearFilters()
          setFilter("keepers")
          setStacking(false)
          setView("grid")
          void load().catch(()=>setError("Flags saved. Refresh the shoot to see them."))
        }}
      />}
      <Modal open={undoOpen} onOpenChange={open=>{if(!undoPending.current)setUndoOpen(open)}} title={copy["C-CUL-01"]}>
        <p>{copy["C-CUL-01b"].replace("{shoot}", shootName)}</p>
        {undoError && <p className="mt-3 text-[var(--warn)]" role="alert">{undoError}</p>}
        <div className="mt-4 flex justify-end gap-2">
          <Button disabled={undoBusy} onClick={() => setUndoOpen(false)}>Cancel</Button>
          <Button variant="danger" data-testid="confirm-undo" disabled={!allowUndo} onClick={()=>void undoCull()}>
            {undoBusy ? "Undoing…" : "Undo cull"}
          </Button>
        </div>
      </Modal>
    </div>
  )
}

function CompareOrder({pair}:{pair:ComparePair}) {
  if(pair.frames.length!==2) return <span className="compare-count">{pair.frames.length} photos</span>
  return <button type="button" className="compare-swap" aria-label="Swap sides" aria-keyshortcuts="S"
    title="Swap sides (S)" onClick={pair.swap}>
    <ArrowLeftRight size={15}/><span>Swap sides</span>
  </button>
}

function CandidateNav({pair,frames}:{pair:ComparePair;frames:Frame[]}) {
  return <>
    <button aria-label="Previous candidate" title="Previous candidate (←) · Previous burst (⌥←)" disabled={!pair.previous} onClick={()=>pair.move(-1)}><ChevronLeft/></button>
    <PhotoJump frames={frames} position={pair.index} visit={pair.visit}/>
    <button aria-label="Next candidate" title="Next candidate (→) · Next burst (⌥→)" disabled={!pair.next} onClick={()=>pair.move(1)}><ChevronRight/></button>
  </>
}

function useEyeSwap(shootId: string, frame: Frame | undefined | null, frames: Frame[] | null,
  blocked: boolean, note: (value: string | null) => void, apply: (before: Frame[], after: Frame[]) => void) {
  const running = useRef(false)
  const [busy, setBusy] = useState(false)
  const alternate = frame?.open_eye_alternate_id ? frames?.find(f=>f.id===frame.open_eye_alternate_id) : undefined
  const eligible = alternate && alternate.id !== frame?.id && alternate.eyes === "open" &&
    alternate.group_id && alternate.group_id === frame?.group_id && !alternate.misfire &&
    !alternate.blur && !alternate.duplicate_of && !(alternate.locked_manual && alternate.pick !== 1)
  const swap = async () => {
    if (!frame || !eligible || !alternate || running.current || blocked) return
    running.current = true
    setBusy(true)
    note(null)
    const before = [frame, alternate]
    const expected = Object.fromEntries(before.map(f=>[f.id, [f.pick, f.rating, f.locked_manual]]))
    try {
      const result = await api<{frame: Frame; alternate: Frame}>(
        `/shoots/${shootId}/frames/${frame.id}/swap-alternate`,
        {method: "POST", body: JSON.stringify(expected)})
      apply(before, [result.frame, result.alternate])
      note(`Swapped flags and ratings for ${frame.filename} and ${alternate.filename}.`)
    } catch (error) {
      note(error instanceof ApiError ? error.message : "Couldn’t swap photos. Reload the burst and try again.")
    } finally {
      running.current = false
      setBusy(false)
    }
  }
  return {swap, busy, blocked, alternate: eligible ? alternate : undefined}
}

function mergeSwap(current: Frame[], before: Frame[], after: Frame[]) {
  return current.map(item => {
    const index = before.findIndex(f=>f.id===item.id)
    if (index < 0) return item
    // A newer manual decision may have arrived while the request was in flight.
    const prior = before[index]
    if (item.pick !== prior.pick || item.rating !== prior.rating || item.locked_manual !== prior.locked_manual) return item
    const {pick, rating, locked_manual, user_pick, user_rating} = after[index]
    return {...item, pick, rating, locked_manual, user_pick, user_rating}
  })
}

function mergePatch(frames:Frame[], id:string, patch:Frame["blink_patch"]) {
  return frames.map(f=>f.id===id ? {...f,blink_patch:patch} : f)
}

function BlinkControls({
  reviewProof,
  frame,
  eyeSwap,
  shootId,
  enabled, onEnabled,
  onPatch,
  onNote,
}: {
  frame: Frame
  reviewProof?: ProofReview
  eyeSwap: ReturnType<typeof useEyeSwap>
  shootId: string
  enabled: boolean
  onEnabled: ()=>void
  onPatch: (id:string, patch:Frame["blink_patch"])=>void
  onNote: (note: string | null) => void
}) {
  const [working,setWorking] = useState<string|null>(null)
  const running = useRef(false)
  const busy = !!working || eyeSwap.blocked || eyeSwap.busy
  const showSwap = !frame.blink_patch && eyeSwap.alternate
  const [review,setReview] = useState("")
  const group = (frame.eyes==="closed" && !!frame.blink_faces?.length) || (frame.eyes==="partial" && frame.faces?.some(f=>f.main && !!f.person_key))
  const showFix = !frame.blink_patch && (group || !!frame.patchable)
  async function repair(choices?:Record<string,string>) {
    if (running.current || busy) return
    const previous = frame.blink_patch
    if (!previous && !enabled && !choices) return onNote("Turn on Fix Blink in Settings to use a burst donor.")
    running.current = true
    setWorking(frame.id)
    onNote(null)
    try {
      if (previous) {
        await api(`/blink-patches/${previous.id}`,{method:"DELETE"})
        onPatch(frame.id,null)
        return
      }
      if (!enabled && choices) {
        await api("/settings",{method:"PUT",body:JSON.stringify({blinkfix_enabled:true})})
        onEnabled()
      }
      const started = await api<{job_id:string}>(`/shoots/${shootId}/frames/${frame.id}/blinkfix`,{method:"POST",body:JSON.stringify(choices)})
      const job = await waitJob(started.job_id)
      const result = job.result as {ok?:boolean; message?:string; patch_id?:string; proof?:string; donor_frame_id?:string} | undefined
      if (!result?.ok || !result.patch_id || !result.proof) {
        onNote(result?.message || "Couldn’t fix the blink. Review the burst.")
        return
      }
      const patch = {id:result.patch_id,proof:result.proof,donor_frame_id:result.donor_frame_id}
      // The repair already succeeded. Its preview can be shown even if the region request fails.
      const detail = await api<Frame>(`/frames/${frame.id}`).catch(()=>null)
      onPatch(frame.id,detail ? detail.blink_patch : patch)
    } catch (error) {
      onNote(error instanceof ApiError ? error.message : previous ? "Couldn’t undo the repair. Try again." : "Couldn’t fix the blink. Review the burst.")
    } finally {
      running.current = false
      setWorking(null)
    }
  }
  if (!showSwap && !showFix && !frame.blink_patch) return null
  return (
    <div className="blink-actions" aria-busy={!!working}>
      {review===frame.id && showFix && <GroupRepair key={frame.id} frame={frame} shootId={shootId}
        enabled={enabled} busy={busy} close={()=>setReview("")} apply={choices=>{setReview("");void repair(choices)}}/>}
      {showSwap && (
        <Button
          data-testid="swap-open-eye"
          size="sm"
          disabled={busy}
          title={`Swap flags and ratings with ${showSwap.filename} (Shift+S). Press C to compare first.`}
          onClick={() => void eyeSwap.swap()}
        >
          <ArrowLeftRight aria-hidden="true" size={15}/><span>{eyeSwap.busy ? "Swapping…" : "Swap with open eyes"}</span>
        </Button>
      )}
      {showFix && (
        <Button
          data-testid="fix-blink"
          size="sm"
          variant="outline"
          title={group ? "Keep this photo and choose open eyes from the burst" : enabled ? "Fix blink from the burst donor" : "Turn on Fix Blink in Settings"}
          disabled={busy} onClick={()=>group ? setReview(frame.id) : void repair()}
        >
          <WandSparkles aria-hidden="true" size={15}/><span>{working===frame.id ? "Checking eyes…" : group ? "Repair eyes…" : "Fix Blink"}</span>
        </Button>
      )}
      {frame.blink_patch && (reviewProof && frame.blink_patch.proof
        ? <ProofSwitch review={reviewProof}/>
        : <span role="status">Eyes repaired</span>)}
      {frame.blink_patch && (
        <Button
          data-testid="undo-blink"
          size="sm"
          variant="outline"
          disabled={busy} onClick={()=>void repair()}
        >
          <Undo2 aria-hidden="true" size={15}/><span>{working===frame.id ? "Undoing…" : "Undo fix"}</span>
        </Button>
      )}
    </div>
  )
}

function useFaceFocus(frame:Frame|null|undefined, mode:ZoomMode, setMode:(m:ZoomMode)=>void) {
  const [chosen,setChosen] = useState<{frame:Frame;box:number[]|null}>()
  const faces = useMemo(()=>frame ? reviewFaces(frame) : [],[frame])
  // Grid can open Loupe directly on a face before its frame data arrives.
  if (mode==="face" && !chosen && frame && faces.length) setChosen({frame,box:faces[0].box})
  // Keep the initial track even when the active tile has no unique match.
  // A missing face must not silently replace the subject with someone else.
  const anchor = mode==="face" && chosen?.box ? {frame:chosen.frame,box:chosen.box} : null
  const box = mode!=="face" || !frame ? null : !anchor ? faces[0]?.box ?? null :
    anchor.frame.id===frame.id ? anchor.box : linkedBox(anchor.frame,anchor.box,frame)
  const index = box ? faces.findIndex(f=>sameBox(f.box,box)) : -1
  function choose(next:number[]) {
    if (!frame) return
    setChosen({frame,box:next})
    setMode("face")
  }
  function step(reverse=false) {
    if (!frame) return
    if (!faces.length) {
      if (!anchor) setChosen({frame,box:null})
      return
    }
    const i = index<0 ? reverse ? faces.length-1 : 0 : (index+(reverse?-1:1)+faces.length)%faces.length
    choose(faces[i].box)
  }
  return {faces,index,box,anchor,step,choose,fit:()=>setMode("fit"),
    missing:!!frame && !faces.length && (mode==="face" || chosen?.frame.id===frame.id && !chosen.box)}
}

function FaceNavigator({focus,proof,compare}:{focus:ReturnType<typeof useFaceFocus>;proof?:boolean;compare?:boolean}) {
  const {faces,index,box,step,fit} = focus
  if (focus.anchor && !box) return <div className="face-navigator cinema-hide" role="group" aria-label="Face review">
    <span role="status">No matching face</span>
    {!!faces.length && <button title="Start a new face review (F)" onClick={()=>step()}>Review faces</button>}
    <button aria-label="End face review" title="Fit photo (Esc)" onClick={fit}><X/></button>
  </div>
  if (!faces.length && !box) return null
  const status = proof ? "Repair preview" : ["Closed","Partial","Uncertain","Open"][faces[index]?.priority]
  return <div className="face-navigator cinema-hide" role="group" aria-label="Face review">
    {!box ? <button title="Review detected faces (F)" onClick={()=>step()}><ScanEye/> {faces.length===1?"Review face":`Review ${faces.length} faces`}</button> : <>
      {faces.length>1 && <button aria-label="Previous face" title="Previous face (Shift F)" onClick={()=>step(true)}><ChevronLeft/></button>}
      <span role="status">{index<0 ? "Face" :
        <>Face {index+1} of {faces.length}<span className={compare ? "sr-only" : undefined}> · {status}</span></>}</span>
      {faces.length>1 && <button aria-label="Next face" title="Next face (F)" onClick={()=>step()}><ChevronRight/></button>}
      <button aria-label="End face review" title="Fit photo (Esc)" onClick={fit}><X/></button>
    </>}
  </div>
}

export function LoupePage() {
  const {shootId} = useParams()
  return <ReviewSession key={shootId}/>
}

function ReviewSession() {
  const fromFinder = useLocation().state?.fromFinder === true
  const { shootId = "", frameId } = useParams()
  const navigate = useNavigate()
  const review = useReviewState(shootId)
  const [initial] = useState({review, frameId})
  // Keep a stable review queue while picks change. Re-evaluate filters on return.
  const [allFrames, setFrames] = useState<Frame[]>([])
  const [queue, setQueue] = useState<Set<string>>()
  const frames = useMemo(()=>queue ? allFrames.filter(f=>queue.has(f.id)) : allFrames,[queue,allFrames])
  const [selectedIds, setSelectedIds] = useCullSelection(shootId)
  const film=useStripVisibility("review")
  const [inspector, setInspector] = usePhotoInspector("loupe")
  const [issue, setIssue] = useState("")
  const [loaded, setLoaded] = useState(false)
  const decision = usePhotoDecision(shootId, updated =>
    setFrames(current=>current.map(item=>item.id===updated.id ? {...item,...updated} : item)))
  const shareFocus = useContext(FrameFocus)
  const [info, setInfo] = useState(false)
  const [autoAdvance, setAutoAdvance] = useState(review?.autoAdvance ?? false)
  useEffect(()=>{shareFocus({id:frameId ?? null,review:review && {...review,autoAdvance}});return ()=>shareFocus(null)},[frameId,shareFocus,review,autoAdvance])
  const [view, setView] = useState<"loupe" | "survey" | "compare">("loupe")
  const [surveyLayout, setSurveyLayout] = useState<"2up" | "4up">("2up")
  const inspect = useLocation().state?.inspect === true
  const {root:workspaceRoot,entry,remember}=useWorkspaceView(frameId,"loupe")
  const [zoomMode, setZoomMode] = useState<ZoomMode>(inspect ? "face" : entry?.width ? "custom" : "fit")
  const [customZoom, setCustomZoom] = useState<{scale:number; x:number; y:number; width?:number}>(()=>
    entry?.width ? {scale:1,x:entry.x,y:entry.y,width:entry.width} : {scale:1,x:.5,y:.5})
  const [zoomToken, setZoomToken] = useState(0)
  const [nudge, setNudge] = useState<{ factor: number; id: number } | null>(null)
  const [compareNote, setCompareNote] = useState<string | null>(null)
  const [blinkNote, setBlinkNote] = useState<string | null>(null)
  const [blinkfixOn, setBlinkfixOn] = useState(false)
  const [eyeHot, setEyeHot] = useState(false)
  const [previousId, setPreviousId] = useState(frameId)
  if (previousId !== frameId) {
    setPreviousId(frameId)
    setBlinkNote(null)
    const group = frames.find(f=>f.id===previousId)?.group_id
    const sameBurst = group && frames.find(f=>f.id===frameId)?.group_id===group
    if (view!=="compare" && (zoomMode==="custom" || (zoomMode==="face" && !sameBurst))) setZoomMode("fit")
  }

  useEffect(() => {
    void api<{ blinkfix_enabled?: boolean }>("/settings").then((payload) => setBlinkfixOn(Boolean(payload.blinkfix_enabled)))
  }, [])

  useEffect(() => {
    const request = new AbortController()
    const {review, frameId} = initial
    void api<{ frames: Frame[] }>(`/shoots/${shootId}/frames?review=true`, {signal:request.signal})
      .then(({frames})=>{
        if (request.signal.aborted) return
        const matches = review ? matchingFrames(frames, groupIndex(frames), review) : frames
        setQueue(matches.length < frames.length && matches.some(f=>f.id===frameId)
          ? new Set(matches.map(f=>f.id)) : undefined)
        setFrames(frames)
      })
      .catch(err=>{if (!request.signal.aborted) setIssue(err.message)})
      .finally(()=>{if (!request.signal.aborted) setLoaded(true)})
    return ()=>request.abort()
  }, [shootId,initial])

  useEffect(()=>{
    if (!frameId && frames[0]) navigate(`/shoots/${shootId}/loupe/${frames[0].id}`, {replace:true})
  }, [frameId,frames,shootId,navigate])

  function developPhoto(id:string) {
    const context = view==="survey" ? {
      shootId, filter:"all", v2Filter:"all", query:"", columns:4, infantMode:false,
      ...review, autoAdvance, batch:[id],
    } : resumeReview
    navigate(`/shoots/${shootId}/edit/${id}`,{state:{review:context}})
  }

  function backToGrid() {
    if (fromFinder) return navigate("/shoots?view=photos", {replace:true})
    navigate(`/shoots/${shootId}/cull${frameId ? "?focus=" + frameId : ""}`, {state:{review:review && {...review,autoAdvance}}})
  }

  function showPhoto(id: string) {
    navigate(`/shoots/${shootId}/loupe/${id}`, {replace:true,state:{review,fromFinder}})
  }

  const index = frameId ? frames.findIndex(frame => frame.id === frameId) : 0
  const frame = frames[index]
  const preview = useProofReview(view==="loupe" ? frame?.blink_patch : null)
  const eyeSwap = useEyeSwap(shootId, frame, allFrames, decision.pending > 0, setBlinkNote,
    (before, after) => setFrames(current=>mergeSwap(current, before, after)))
  const libraryIndex = queue ? allFrames.indexOf(frame) : index
  const resumeReview = useMemo(() => review && {...review, autoAdvance}, [review, autoAdvance])
  useLibraryPlace(shootId, frame?.id === frameId ? frameId : undefined, "loupe", libraryIndex, resumeReview,
    frames.length<allFrames.length ? index : -1, frames.length, review?.v2Filter==="picked")
  const focus = useFaceFocus(frame,zoomMode,setZoomMode)
  const faceBox = focus.box
  const canCompareFaces=view==="loupe" && !preview.src && !(focus.anchor && !faceBox)
  const expressions=useExpressions(frame,allFrames,canCompareFaces,faceBox,focus.choose)
  const selected = useMemo(() => new Set(selectedIds), [selectedIds])

  useEffect(() => {
    if (!frame) return
    const neighbors = [frames[index + 1], frames[index + 2], frames[index - 1]].filter(Boolean) as Frame[]
    prefetchUrls(neighbors.map((item) => previewUrl(item.id)))
  }, [frame, frames, index])

  useLayoutEffect(() => {
    function go(next: Frame | undefined) {
      if (next) showPhoto(next.id)
    }
    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented) return
      if (!frame || typingTarget(event.target) || document.querySelector('[role="dialog"]')) return
      if ((event.key === "Enter" || event.code === "Space") && event.target instanceof Element && event.target.closest("button")) return
      if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase()==="z") {
        event.preventDefault()
        if (!event.repeat) decision.undo()
        return
      }
      if (nativeAccelerator(event)) return
      if (event.metaKey && event.shiftKey) return
      if (!event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey && (event.key === "d" || event.key === "D")) {
        event.preventDefault()
        developPhoto(frame.id)
        return
      }
      if (event.shiftKey && !event.metaKey && !event.ctrlKey && !event.altKey && (event.key === "S" || event.key === "s")) {
        event.preventDefault()
        if (!event.repeat) void eyeSwap.swap()
        return
      }
      if (!event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey && (event.key === "m" || event.key === "M") && preview.regions.length) {
        event.preventDefault()
        if (!event.repeat) preview.outline(current=>!current)
        return
      }
      const command = cullCommand(
        { key: event.key, code: event.code, meta: event.metaKey, ctrl: event.ctrlKey, alt: event.altKey, shift: event.shiftKey },
        view === "loupe" ? "loupe" : "compare",
      )
      if (!command || command.type === "loupe") return
      event.preventDefault()
      if (event.key==="Escape" && zoomMode==="face" && view!=="survey") {
        setZoomMode("fit")
        return
      }
      if (command.type === "grid") {
        if (view !== "loupe") setView("loupe")
        else backToGrid()
        return
      }
      if (command.type === "swap") {
        if(!event.repeat) pair.swap()
        return
      }
      if (command.type === "pin") {
        if(!event.repeat) pair.toggle(frame.id)
        return
      }
      if (pair.referenceId && ["prev","prev-group","next","next-group"].includes(command.type)) {
        if (command.type.endsWith("-group")) pair.jumpBurst(command.type === "next-group" ? 1 : -1)
        else pair.move(command.type === "prev" ? -1 : 1)
        return
      }
      if (command.type === "next") {
        go(navigation[position+1])
        return
      }
      if (command.type === "prev") {
        go(navigation[position-1])
        return
      }
      if (command.type === "next-group" || command.type === "prev-group") {
        if(view==="compare") return go(navigation[position+(command.type==="next-group"?1:-1)])
        const pool = command.type === "next-group" ? frames.slice(index + 1) : frames.slice(0, index).reverse()
        go(pool.find((item) => item.group_id !== frame.group_id) || pool[0])
        return
      }
      if (command.type === "zoom") {
        setZoomToken((current) => current + 1)
        return
      }
      if (command.type === "face-focus") {
        if (!event.repeat && view!=="survey") focus.step(command.reverse)
        return
      }
      if (command.type === "zoom-by") {
        setNudge({ factor: command.factor, id: Date.now() })
        return
      }
      if (command.type === "zoom-preset") {
        setZoomMode(command.preset)
        return
      }
      if (command.type === "info") {
        setInfo((current) => !current)
        return
      }
      if (command.type === "auto-advance") {
        setAutoAdvance((current) => !current)
        return
      }
      if (command.type === "survey") {
        toggleSurvey()
        return
      }
      if (command.type === "compare") return toggleCompare()
      if(event.repeat || event.isComposing) return
      if (command.type === "pick") void flag({ pick: 1 })
      if (command.type === "reject") void flag({ pick: -1 })
      if (command.type === "unflag") void flag({ pick: 0 })
      if (command.type === "rate") void flag({ rating: command.stars })
      if (command.type === "label") {
        const next = frame.label === command.color ? "" : command.color
        void flag({ label: next })
      }
    }
    function onShortcut(event: Event) {
      if ((event as CustomEvent<string>).detail === "loupe-toggle") backToGrid()
    }
    window.addEventListener("keydown", onKey)
    window.addEventListener("aos-shortcut", onShortcut)
    return () => {
      window.removeEventListener("keydown", onKey)
      window.removeEventListener("aos-shortcut", onShortcut)
    }
  })

  const compared = frames.filter(item=>selected.has(item.id)).slice(0,4)
  const pair=useComparePair(view==="compare",frames,selected,setSelectedIds,showPhoto)
  const navigation = view==="compare" && !pair.referenceId ? pair.frames : frames
  const position = navigation.findIndex(f=>f.id===frame?.id)
  const visit = pair.referenceId ? pair.visit : showPhoto
  const nextPhoto = pair.referenceId ? pair.next : navigation[position+1]
  function toggleSurvey() {
    setCompareNote(null)
    if(view==="survey") return setView("loupe")
    if(compared.length>=2 && !selected.has(frame.id)) showPhoto(compared[0].id)
    setView("survey")
  }
  function toggleCompare() {
    setCompareNote(null)
    if (view==="compare") return setView("loupe")
    const chosen = frames.filter(f=>selected.has(f.id))
    if(chosen.length>4) return setCompareNote("Select up to four photos in the filmstrip to compare.")
    if(chosen.length<2) {
      const other = comparePartner(frames,index,eyeSwap.alternate)
      if(!other) return setCompareNote("Compare needs two photos.")
      const shown = new Set(frames.map(f=>f.id))
      setSelectedIds(ids=>[...ids.filter(id=>!shown.has(id)),frame.id,other.id])
    } else if(!selected.has(frame.id)) showPhoto(chosen[0].id)
    if (zoomMode!=="face" || !focus.box) setZoomMode("fit")
    setView("compare")
  }

  const afterLoupeDecision=useAutoAdvance(frame?.id,autoAdvance,view+":"+pair.referenceId)
  function flag(body: { pick?: number; rating?: number; label?: string }) {
    decision.save(frame,body,afterLoupeDecision(()=>{
      if (nextPhoto) visit(nextPhoto.id)
    }))
  }

  if (!frame) return <div className="studio-empty">
    <p role="status">{issue || (!loaded ? "Loading photos…" : frameId ? "This photo is no longer available." : "No photos in this shoot.")}</p>
    {loaded && <Button onClick={backToGrid}>{fromFinder ? "Back to photo results" : "Back to grid"}</Button>}
  </div>

  const groupFrames = allFrames.filter((item) => (item.group_id || item.id) === (frame.group_id || frame.id))
  const v2 = frameV2Meta(frame, groupFrames.length ? groupFrames : [frame], false)
  const stMeta = V2_STATE_META[v2.state]
  const frameDetail=frame.blur==null ? null : frame.blur ? "Frame looks soft" : focus.faces.length ? null : "No blur flagged"
  const faceTools=<FaceNavigator focus={focus} proof={!!preview.src}/>
  const exposureInfo=[frame.focal ? frame.focal+" mm" : null,frame.aperture ? "ƒ/"+frame.aperture : null,
    frame.shutter,frame.iso ? "ISO "+frame.iso : null].filter(Boolean).join("  ·  ")
  const fileInfo=[frame.filename.match(/\.([a-z0-9]{2,6})$/i)?.[1].toUpperCase(),
    frame.width && frame.height ? frame.width.toLocaleString()+" × "+frame.height.toLocaleString() : null,
    frame.bit_depth ? frame.bit_depth+" bit" : null].filter(Boolean).join("  ·  ")

  const original = frame.blink_patch ? previewUrl(frame.id,"original") : previewUrl(frame.id, "full")
  const proof = preview.src
  const sources = frame.blink_patch?.sources?.map(source=>({
    bbox:source.bbox, filename:allFrames.find(f=>f.id===source.donor_frame_id)?.filename,
  }))
  const src = proof || original
  const boxes: OverlayBox[] = []
  if(expressions.visible && expressions.box)boxes.push({id:"expression",bbox:expressions.box,color:"var(--accent-tint)"})
  if (eyeHot && !proof) {
    for (const [index, face] of (frame.blink_faces || []).entries()) {
      if (face.bbox && face.bbox.length >= 4) boxes.push({ id: `blink-${index}`, bbox: face.bbox, color: "#e06a5f" })
    }
  }
  if (preview.outlined) {
    preview.regions.forEach((bbox,i)=>boxes.push({id:"patch-"+i,bbox,color:"#e6c07b"}))
  }
  const stage = {
    mode: zoomMode,
    custom: customZoom,
    onCustom: setCustomZoom,
    onMode: setZoomMode,
    zoomToken,
    nudge,
    info,
    faceBox,
  }


  const dock=<ReviewDock frame={frame} flag={flag} decision={decision}
    auto={autoAdvance} toggleAuto={()=>setAutoAdvance(v=>!v)}/>
  return (
    <div ref={workspaceRoot} className="loupe-workspace relative flex h-full min-h-0 flex-col overflow-hidden">
      <header className="loupe-tools cinema-hide" data-view={view}>
        <div className="review-head">
          <div className="review-jump">
            <button title={fromFinder?"Photo results (G)":"Grid (G)"} aria-label={fromFinder?"Back to photo results":"Back to grid"} onClick={backToGrid}><LayoutGrid/></button>
          </div>
        <div className="review-modes">
          <button aria-label="Loupe" aria-pressed={view==="loupe"} title="Loupe" onClick={()=>{setView("loupe");setCompareNote(null)}}><Maximize2/><span>Loupe</span></button>
          <button aria-label="Compare" aria-pressed={view==="compare"} title="Compare (C)" onClick={toggleCompare}><Columns2/><span>Compare</span></button>
          <button aria-label="Survey" aria-pressed={view==="survey"} title="Survey (N)" onClick={toggleSurvey}><GalleryHorizontal/><span>Survey</span></button>
        </div>
        </div>
        {view==="loupe" && dock}
        <div className="review-head">
        <div className="review-links">
          {view==="loupe" && <Keywords key={frame.id} shoot={shootId} ids={[frame.id]} filename={frame.filename}/>}
          {view==="loupe" && <button aria-label="Photo details" aria-controls="review-details" aria-expanded={inspector} onClick={()=>setInspector(!inspector)}><PanelRight/></button>}
          <button className="review-edit" title="Edit photo (D)" onClick={()=>developPhoto(frame.id)}>{view==="survey" ? "Edit photo" : "Edit"} <ArrowRight/></button>
        </div>
        </div>
      </header>
      {issue && <div role="alert" className="px-4 py-2 text-xs text-[var(--warn)]">{issue}<button className="ml-3 underline" onClick={()=>setIssue("")}>Dismiss</button></div>}
      <div className={view==="compare" ? "compare-tools" : "contents"}>
        {view==="compare" && <><CompareOrder pair={pair}/><FaceNavigator focus={focus} compare/></>}
        <BlinkControls reviewProof={view==="loupe" ? preview : undefined} frame={frame} eyeSwap={eyeSwap} shootId={shootId} enabled={blinkfixOn} onEnabled={()=>setBlinkfixOn(true)} onPatch={(id,patch)=>setFrames(current=>mergePatch(current,id,patch))} onNote={setBlinkNote}/>
      </div>
      {compareNote && (
        <p className="px-4 py-1 text-[12px]" role="status" data-testid="compare-note">
          {compareNote}
        </p>
      )}
      {focus.missing && !focus.anchor && (
        <p className="px-4 py-1 text-[12px] text-[var(--ink)]" data-testid="face-note">
          No face box on this frame.
        </p>
      )}
      {blinkNote && (
        <p className="px-4 py-1 text-[12px] text-[var(--ink)]" role="status" data-testid="blink-note">
          {blinkNote}
        </p>
      )}
      <div className="loupe-content">
      {view === "compare" && compared.length >= 2 ? (
        <CompareView frames={pair.frames} pair={pair} activeId={frame.id} onFocus={showPhoto} {...stage}
          faceSource={focus.anchor?.frame} faceBox={focus.anchor?.box ?? faceBox}/>
      ) : view === "survey" ? (
        <div className="flex min-h-0 flex-1" data-testid="survey-view">
          <BurstSurvey
            shootId={shootId}
            frames={frames}
            activeId={frame.id}
            selectedIds={selectedIds}
            layout={surveyLayout}
            onLayout={setSurveyLayout}
            onFocus={showPhoto}
            onFrames={updates=>setFrames(current=>mergeDecisions(current,updates))}
          />
        </div>
      ) : (
        <div className="review-stage flex min-h-0 flex-1 flex-col md:flex-row">
          <div className="relative min-h-0 min-w-0 flex-1 bg-black" data-photo-stage="" data-frame-id={frame.id}
            onClick={e=>{
              if(!expressions.available || e.detail!==1 || !(e.target instanceof HTMLImageElement) ||
                e.target.dataset.testid!=="loupe-image" || e.metaKey || e.shiftKey || e.altKey || e.ctrlKey)return
              const rect=e.target.getBoundingClientRect()
              const x=(e.clientX-rect.left)/rect.width,y=(e.clientY-rect.top)/rect.height
              const match=expressions.faces.filter(({box:[u,v,w,h]})=>x>=u && x<=u+w && y>=v && y<=v+h)
              if(match.length===1){focus.fit();expressions.select(match[0].box)}
            }}>
            <ZoomStage
              detailId={frame.id}
              src={src}
              thumbnail={proof || frame.blink_patch ? undefined : previewUrl(frame.id)}
              alt={frame.filename}
              testId="loupe-image"
              rememberPosition={remember}
              onProof={proof ? preview.loaded : undefined}
              imageW={frame.width}
              imageH={frame.height}
              mode={zoomMode}
              custom={customZoom}
              onCustom={setCustomZoom}
              onMode={setZoomMode}
              zoomToken={zoomToken}
              nudge={nudge}
              boxes={boxes}
              faceBox={faceBox}
            />
            {info && <InfoOverlay frame={frame} proof={!!proof} />}
            {!inspector && faceTools}
          </div>
          {inspector && <PanelDivider side="review"/>}
          <aside id="review-details" hidden={!inspector} className="review-details cinema-hide" data-testid="key-faces">
            <section className="review-overview">
            {proof ? <>
              <div className="review-summary">
                <span>{preview.image===null ? "Preview unavailable" : "Review repair"}</span>
                <span>{preview.regions.length>1 ? preview.regions.length+" faces" : ""}</span>
              </div>
              {preview.image===null
                ? <p role="alert">Retry the preview or view the original.</p>
                : <p>Hold Space to see the original.</p>}
            </> : frame.blink_patch ? <>
              <div className="review-summary">
                <span>Original photo</span>
                <span title={decisionSummary(frame)}>{reviewLabel(v2)}</span>
              </div>
              <p data-testid="eye-badge">{[frame.eyes && eyeLabel(frame),frameDetail].filter(Boolean).join(" · ")}</p>
            </> : <>
            <div className="review-summary">
              <span data-testid="loupe-state-pill" style={{color:stMeta.textColor}}>{reviewLabel(v2)}</span>
              <span>{v2.groupSize > 1 ? v2.rankLabel : null}</span>
            </div>
            <p data-testid="loupe-reason">{decisionSummary(frame).replace(/ · Eyes: can't tell/g,"").replace(/^Kept: best available frame in B[0-9]+/, v2.groupSize > 1 ? "Highest ranked in this burst" : "AI suggestion")}</p>
            <div className="review-tags">
              {frame.eyes && frame.eyes!=="no_faces" && (focus.faces.length!==1 || eyeLabel(frame)!=="Eyes open") && <span data-testid="eye-badge" onMouseEnter={()=>setEyeHot(true)} onMouseLeave={()=>setEyeHot(false)}>{eyeLabel(frame)}</span>}
              {frameDetail && <span title="Overall frame assessment. Inspect individual faces below.">{frameDetail}</span>}
            </div>
            </>}
            </section>
            {inspector && <EyeZoomStrip proof={proof ? preview : undefined} sources={sources} frameId={frame.id} selected={focus.box} onFocusFace={focus.choose}/>}
            {inspector && faceTools}
            {expressions.available && <button className="expressions-trigger" aria-pressed={expressions.visible}
              title="Click a face or hold V to compare the burst" aria-keyshortcuts="V" onClick={expressions.toggle}>
              <ScanEye size={16}/>Compare expressions<kbd>V</kbd>
            </button>}
            <section className="review-meta" aria-label="Photo information">
              <div className="review-file">
                {frame.camera ? <Camera size={17} aria-hidden/> : <FileImage size={17} aria-hidden/>}
                <strong data-testid={frame.camera?"loupe-camera":undefined}>
                  {frame.camera ? friendlyCamera(frame.camera) : frame.filename}
                </strong>
              </div>
              {frame.lens && <span>{frame.lens}</span>}
              {exposureInfo && <span className="capture-settings">{exposureInfo}</span>}
              {fileInfo && <span>{fileInfo}</span>}
              {inspector && <RevealOriginal key={frame.id} id={frame.id}/>}
            </section>
            {(frame.iso || 0) >= 3200 && (
              <p className="mt-4 text-[12px] text-[var(--warn)]" title="High ISO. Run Denoise in Lightroom.">
                Denoise suggested
              </p>
            )}
          </aside>
        </div>
      )}
      <div className="loupe-decisions">
        {decision.feedback}
        {view==="compare" && dock}
      </div>
      <div data-folded={!film.visible} className="edit-strip photo-rail cinema-hide" data-expressions={expressions.visible}>
        <ExpressionStrip frame={frame} view={expressions}/>
        <div className="strip-nav">
          <span title={frame.filename}>{frame.filename}</span>
          <div>
          {pair.referenceId ? <CandidateNav pair={pair} frames={frames}/> : <>
            <button aria-label="Previous photo" disabled={!navigation[position-1]} onClick={()=>showPhoto(navigation[position-1].id)}><ChevronLeft/></button>
            <PhotoJump frames={navigation} position={position} visit={showPhoto}/>
            <button aria-label="Next photo" disabled={!navigation[position+1]} onClick={()=>showPhoto(navigation[position+1].id)}><ChevronRight/></button>
          </>}
          </div>
        </div>
        {film.toggle}
        {film.visible && <PanelDivider side="film"/>}
      {film.visible ? <Filmstrip
        frames={frames}
        activeId={frame.id}
        selected={selected}
        referenceId={pair.referenceId}
        onOpen={id=>{if(pair.referenceId) return pair.visit(id);if(view==="compare" && !selected.has(id)) setView("loupe");showPhoto(id)}}
        onMeta={id=>{if(view==="compare") setView("loupe");setSelectedIds(current=>current.includes(id)?current.filter(item=>item!==id):[...current,id])}}
      /> : <div className="film-rest"/>}
        {view!=="survey" && <div className="inspection-zoom" role="group" aria-label="Zoom">
          {(["fit","fill","100","200"] as const).map(preset=>
            <button key={preset} aria-pressed={zoomMode===preset || (zoomMode==="custom" && !customZoom.width && String(Math.round(customZoom.scale*100))===preset)}
              onClick={()=>setZoomMode(preset)}>
              {preset==="fit"?"Fit":preset==="fill"?"Fill":preset+"%"}
            </button>)}
          <select aria-label="Loupe scale" value={zoomMode} onChange={e=>setZoomMode(e.target.value as ZoomMode)}>
            <option value="fit">Fit</option><option value="fill">Fill</option><option value="100">100%</option><option value="200">200%</option>
            {zoomMode==="custom" && <option value="custom">Detail</option>}
            {zoomMode==="face" && <option value="face">Face</option>}
          </select>
        </div>}
      </div>
      </div>
    </div>
  )
}
