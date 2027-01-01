import { AgentQueue } from "./StudioAgents.tsx"
import { saveVersions, chooseComparison, latestVersions, comparisonRequest, type VersionChoice } from "../lib/studioVersions.ts"
import { StudioBorrow } from "./StudioBorrow.tsx"
import { borrowRequest, targetIssue, type LookDraft, type LookPicker, type LookRequest } from "../lib/studioBorrow.ts"
import { borrowPlan } from "../lib/borrowPlan.ts"
import { ambiguousMatch, heldNames, keepClause, partReply, protection, selectiveRequest, scopedMatch, type MatchSet, type Part } from "../lib/studioBrief.ts"
import { MatchParts } from "./StudioMatchParts.tsx"
import { StudioCapture } from "./StudioCapture.tsx"
import { assistantRequest, captureSeed, type Capture } from "../lib/studioCapture.ts"
import { ChevronDown, History, UserRoundPlus } from "lucide-react"
import { ChatLook, LookStart, ConversationShelf, PastTurns } from "./StudioConversations.tsx"
import { lookPlan } from "../lib/chatExamples.ts"
import { setupRequest, type SetupRequest, fresh, recognition, reusable, withParent, type Entry, type Turn } from "../lib/studioConversations.ts"
import { useStudioConversations } from "../lib/useStudioConversations.ts"
import { StudioGalleryFixes } from "./StudioGalleryFixes.tsx"
import { StudioGallery, GalleryFindings, type GalleryFocus } from "./StudioGallery.tsx"
import { galleryQuestion, galleryCorrection, fixTopic, type CorrectionRequest, followGallery, type GalleryScope, type GalleryCard, type View as GalleryView } from "../lib/studioGallery.ts"
import { StudioCritique, type ReviewEdit } from "./StudioCritique.tsx"
import { critiqueQuestion } from "../lib/studioCritique.ts"
import { StudioBalance, type BalanceRequest } from "./StudioBalance.tsx"
import { StudioColorSet, type ColorCheck } from "./StudioColorSet.tsx"
import { balanceQuestion, lightroomColorQuestion, xmpProofQuestion, colorSampleQuestion } from "../lib/studioBalance.ts"
import { Pipette } from "lucide-react"
import { StudioTonePreview } from "./StudioTone.tsx"
import { lightCondition, toneSummary, type ToneResult } from "../lib/studioTone.ts"
import { StudioProofs } from "./StudioProofs.tsx"
import { proofQuestion, individualQuestion, resumeQuestion } from "../lib/studioProofs.ts"
import { StudioResume } from "./StudioResume.tsx"
import { StudioMoments } from "./StudioMoments.tsx"
import { agentSearch, relatedQuestion, unresolvedRelated, type RelatedSearch } from "../lib/studioMoments.ts"
import { StudioCullAudit, type AuditView } from "./StudioCullAudit.tsx"
import { previewFlags, auditFollowup, auditQuestion, auditReport, type AuditTopic, type AuditRequest, type CullAudit, type FlagProposal } from "../lib/studioCullAudit.ts"
import { ShortlistSheet, type TargetGuide, type ShortlistRequest, type ShortlistResult } from "../cull/ShortlistSheet.tsx"
import { ShortlistAlternatives } from "../cull/ShortlistAlternatives.tsx"
import { burstReceipt, namedBurst, type NamedBurst } from "../lib/burstChoices.ts"
import { CaptureTimeCheck } from "../cull/CaptureTimeCheck.tsx"
import { cullReport, cullStatusQuestion, alternativesQuestion, shortlistQuestion, shortlistUndo, timeCheckQuestion } from "../lib/studioShortlist.ts"
import type { Frame as ReviewPhoto } from "../lib/api.ts"
import { StudioBrushReview } from "./StudioBrushReview.tsx"
import { brushDirectionIssue, brushFollowup, type BrushPlan, type BrushRequest } from "../lib/studioBrushReview.ts"
import type { LightingReceipt } from "./StudioLightSet.tsx"
import { StudioLighting } from "./StudioLighting.tsx"
import {
  faceLightQuestion,
  faceBrushRequest,
  brushScope,
  lightingScopes,
  unresolvedLightSet,
  intentionalLight,
  faceFillQuestion,
  softerFaceRequest,
  lightingQuestion,
  type LightingScope,
  type FaceMode,
} from "../lib/studioLighting.ts"
import { StudioDetail, type AreaRequest } from "./StudioDetail.tsx"
import { detailQuestion, type Question } from "../lib/studioDetail.ts"
import { Histogram } from "./StudioHistogram.tsx"
import { brushSummary, colorSummary, explainBrush, handoffQuestion, meterQuestion, readinessQuestion, type Analysis, type BrushCounts, type ColorCounts } from "../lib/studioMeter.ts"
import {
  useCallback,
  useEffectEvent,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ComponentType,
} from "react"
import { useLocation, useNavigate } from "react-router-dom"
import {
  ImagePlus,
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  Check,
  ChevronLeft,
  ChevronRight,
  CirclePlus,
  Ellipsis,
  Images,
  Layers3,
  Maximize2,
  Minimize2,
  Minus,
  PanelLeft,
  PanelRight,
  Plus,
  ChartNoAxesColumn,
  CircleGauge,
  BookmarkPlus,
  ScanEye,
  SlidersHorizontal,
  Sparkles,
  Undo2,
  X,
} from "lucide-react"
import { api, cancelJob, previewUrl, renderUrl, waitJob } from "../lib/api.ts"
import { airy, fullSet, localFollowUp, proposedSet, recentRequests, toolSummary } from "../lib/studioDirector.ts"
import { assistantImage, directStudio, askStudio, useKey } from "../lib/providerSession.ts"
import {
  labels,
  post,
  scopes,
  steps,
  asCount,
  refUrl,
  storyUrl,
  type Choice,
  type Story,
  type Summary,
  type Frame,
  type Plan,
  type Proof,
  type Session,
  type Library,
} from "../lib/studioTools.ts"
import { answerGuide } from "../lib/studioGuide.ts"
import type { ShortcutRow } from "../shortcuts.tsx"
import "../styles/studio-chat.css"
import { StudioLayout } from "./StudioLayout.tsx"
import { StudioExpression } from "./StudioExpression.tsx"
import { StudioDelivery } from "./StudioDelivery.tsx"
import { ExportDialog, type StudioExport } from "../pages/export-dialog.tsx"
import { StudioHistory, type Timeline } from "./StudioHistory.tsx"
import { StudioProfiles, type ProfileCard } from "./StudioProfiles.tsx"
import { StudioSelection } from "./StudioSelection.tsx"
import { SelectionConversation, SelectionLink, StudioSavedSelection } from "./StudioSavedSelection.tsx"
import { incomingRequest, addedPhotos, incomingPlan, type Incoming } from "../lib/studioIncoming.ts"
import { bookmark, chooseStyle, currentSet, canSaveGroup, lastBookmark, resumeQuery, resumePhotos, exactSet, restrictions, savedChoice, type Returning, type SavedPhotos } from "../lib/studioSaved.ts"
import { receptionReview, sceneCommand, type Scene, type SceneMatch } from "../lib/studioScenes.ts"
import { StudioTakes } from "./StudioTakes.tsx"
import { canRevise, displayedTake, alternate, type TakeView } from "../lib/studioTakeView.ts"
import { reviseValues, revisionRequest, type Revision } from "../lib/studioTakes.ts"
import { StudioStage, type Mode } from "./StudioStage.tsx"
import { actionName, changesFor, inWords, preference } from "../lib/studioTools.ts"
import { levels, useGuidance, type Level } from "../lib/useGuidance.ts"
import { Consider, MyStyle, type Tip } from "./StudioGuidance.tsx"
import { GroupRepair } from "../cull/GroupRepair.tsx"
import type { Frame as FullFrame } from "../lib/api.ts"
import { FinishCopy } from "../edit/FinishCopy.tsx"
type Readiness = {
  colorReview?: number
  faceBrushes?: BrushCounts
  lightroomColor?: ColorCounts
  eligible: number
  total: number
  rejected: number
  existing: number
  protected: number
  conflict: number
  offline: number
  unedited: number
  edited: number
}
type CheckPlan = Readiness & { ids: string[]; token: string }

function colorAdvice(count = 0) {
  return count ? " " + asCount(count) + " may look warmer in Lightroom. Compare color before writing." : ""
}

function skippedFiles(batch: Readiness) {
  return Object.entries({
    rejected: batch.rejected,
    "existing edits": batch.existing,
    protected: batch.protected,
    conflicts: batch.conflict,
    offline: batch.offline,
    "without edits": batch.unedited,
    "already edited": batch.edited,
  }).filter(([, n]) => n).map(([key, n]) => n + " " + key)
}

type Media = {
  referenceId?: string
  url: string
  name: string
  id?: string
  caption?: string
  proof?: boolean
}
type Found = { matches: SceneMatch[]; total: number; missing: number; seen: number }
type BrushReview = {
  faces?: "shade" | "bright"
  scope: Exclude<LightingScope, "photo" | "story">
  sourceScope?: "shortlist" | "stars"
  group?: string[]
}
type ShortlistDraft = { sid: string; chat: string; question: string; options: ShortlistRequest }
type ShortlistState = ShortlistDraft & { frames: ReviewPhoto[]; guide?:TargetGuide }
type Bubble = {
  toolCall?: { name:string; arguments:Record<string,unknown>; shoot:string; generation:string; frame?:string }
  toolResult?: string
  check?: { token:string; text:string }
  shortlistReceipt?: { token: string; sample: string[]; incoming?: boolean }
  additions?: Incoming
  afterCull?: ShortlistDraft
  cullAudit?: AuditRequest
  brushReview?: BrushReview
  brushAnchor?: string
  brushed?: boolean
  softened?: boolean
  lightReview?: Proof
  foundGroup?: string[]
  reopened?: boolean
  readingVersions?: boolean
  returning?: Returning
  manual?: string[]
  savedLink?: SavedPhotos
  scene?: Scene
  sceneTurns?: Turn[]
  originalSelection?: SavedPhotos
  earlier?: string
  earlierAgainst?: number
  variations?: TakeView
  gallery?: GalleryCard
  checkedSet?: boolean
  lightReceipt?: LightingReceipt
  profiles?: ProfileCard
  reviewError?: string
  refine?: { text: string; moves: Record<string, number> }
  areaNote?: string
  inspectedProof?: string
  histogram?: Analysis
  history?: Timeline
  delivery?: Plan
  batch?: CheckPlan
  group?: boolean
  masks?: boolean
  suggestion?: Tip
  remember?: boolean
  patch?: string
  storyVersion?: number
  keys?: ShortcutRow[]
  analysis?: Analysis
  question?: string
  text: string
  images?: Media[]
  chart?: Summary
  recipe?: Plan
  link?: [string, string]
  fileSelection?: string[]
  proof?: Proof
  before?: Media
  plan?: Plan
  target?: string
  agent?: string
  type?:
    | "batch"
    | "swap"
    | "point"
    | "restoreEyes"
    | "build"
    | "edit"
    | "apply"
    | "undo"
    | "review"
    | "retry"
    | "done"
  prompt?: string
}
function selectionFor(b: Bubble) {
  if (b.returning) return currentSet(b.returning)
  if (b.type === "apply" && b.plan?.borrowed && b.plan.scope === "group" && b.plan.group)
    return bookmark(b.plan.group, b.plan.matchPart, b.proof?.preserve || b.plan.preserve)
  const plan = b.plan
  if (!b.group || !plan || !canSaveGroup(plan)) return
  const ids = b.scene?.picked ?? b.manual ?? (plan.manualGroup ? [] : (plan.group ?? []))
  return bookmark(
    ids.filter((id) => id !== plan.referenceFrame && id !== plan.exclude),
    plan.matchPart,
    plan.preserve,
  )
}

// Each follow-up freezes the previous reply's membership for branches.
// Only the current reply changes as checkboxes move.
function exchange(b: Bubble, query: string, text: string) {
  const earlier = [...(b.sceneTurns ?? [])]
  const selection = selectionFor(b)
  if (earlier.length) earlier[earlier.length - 1] = { ...earlier.at(-1)!, selection }
  const sceneTurns: Turn[] = [
    ...earlier,
    { role: "user", text: query.slice(0, 5000) },
    { role: "studio", text },
  ]
  return { originalSelection: earlier.length ? b.originalSelection : selection, sceneTurns }
}

function transcript(messages: Bubble[]): Turn[] {
  const turns: Turn[] = []
  for (const b of messages) {
    // Opening a history card is navigation. Only a typed request or an
    // actual change belongs in the transcript.
    if (b.readingVersions) continue
    const frame = b.target || b.images?.[0]?.id
    const question = b.question || b.earlier
    if (question) turns.push({ role: "user", text: question.slice(0, 5000), frame })
    if (b.question) continue
    const proof = b.proof
    const preview = b.type === "apply" || b.earlier
    const changes =
      preview &&
      frame &&
      proof?.total === 1 &&
      !(b.plan?.borrowed && b.plan.scope === "group") &&
      !proof.geometry &&
      !proof.local &&
      !proof.effect
        ? reusable(canRevise(proof, b.plan) ? displayedTake(proof) : changesFor(proof))
        : undefined
    const text = preview
      ? "Preview · " +
        (b.plan?.borrowed ? b.plan.borrowed.title + " · " : "") +
        (changes
          ? Object.entries(changes)
              .map(([k, n]) => preference(k, n, false))
              .join(" · ")
          : "Review again to make changes")
      : b.text || "Studio reply"
    const versions = changes && frame === proof?.frames[0] ? saveVersions(proof, b.plan, b.variations?.against ?? b.earlierAgainst) : undefined
    turns.push({ role: "studio", text: text.slice(0, 5000), frame, changes, versions, selection: b.originalSelection })
    if (b.sceneTurns) turns.push(...b.sceneTurns)
    // Associate only the latest selection with its reply. A branch at an
    // earlier turn must never reveal later choices or restore an approval.
    const selection = selectionFor(b)
    if (selection) turns[turns.length - 1] = { ...turns.at(-1)!, selection }
  }
  return turns
}

type Props = { shootId?: string; frameId?: string; shootName?: string; workspace: string | null }
function signed(value: number) {
  return (value > 0 ? "+" : "") + Number(value.toFixed(2))
}
function shot(f: Frame, rev: number): Media {
  return { url: f.edited ? renderUrl(f.id, "after", rev) : previewUrl(f.id), name: f.filename, id: f.id }
}

function Pair({ proposal, before, exact, compareWith }: { proposal: Proof; before: Media; exact?: boolean; compareWith?: ReturnType<typeof alternate> }) {
  const [split, move] = useState(50)
  return (
    <figure className="sy-pair">
      <div className="sy-wipe">
        <img src={compareWith?.url ?? before.url} alt={compareWith ? "Version " + compareWith.id : "Previous edit"} />
        <img
          src={"data:image/jpeg;base64," + proposal.proof}
          alt="Proposed edit"
          style={{ clipPath: "inset(0 0 0 " + split + "%)" }}
        />
        <i style={{ left: split + "%" }} aria-hidden="true">
          <ChevronLeft />
          <ChevronRight />
        </i>
        <input
          aria-label="Compare previous and proposed edits"
          type="range"
          min="0"
          max="100"
          value={split}
          onChange={(e) => move(Number(e.target.value))}
        />
      </div>
      <figcaption>
        <span>{compareWith ? "Version " + compareWith.id : "Before"}{exact && !compareWith ? " · " + signed(proposal.before) : ""}</span>
        <span>{compareWith ? "Version " + proposal.take : "After"}{exact && !compareWith ? " · " + signed(proposal.after) : ""}</span>
      </figcaption>
    </figure>
  )
}

function Chart({ data, scroll }: { data: Summary; scroll: () => void }) {
  const [group, by] = useState<"camera" | "lens">("camera")
  const numbers = new Map<string, number>()
  for (const pair of data.pairs) {
    const key = pair[group] || "Unknown"
    numbers.set(key, (numbers.get(key) || 0) + pair.count)
  }
  return (
    <div className="sy-chart">
      <div>
        <strong>{asCount(data.total)}</strong>
        <div>
          {(["camera", "lens"] as const).map((k) => (
            <button
              key={k}
              aria-pressed={k === group}
              onClick={() => {
                by(k)
                requestAnimationFrame(scroll)
              }}
            >
              {k === "camera" ? "Cameras" : "Lenses"}
            </button>
          ))}
        </div>
      </div>
      {Array.from(numbers)
        .sort((a, b) => b[1] - a[1])
        .map(([name, count]) => (
          <div className="sy-bar" key={name}>
            <span>{name}</span>
            <b>{count}</b>
            <meter min={0} max={Math.max(1, data.total)} value={count} aria-label={name} />
          </div>
        ))}
    </div>
  )
}

function MediaGrid({ items, enlarge }: { items: Media[]; enlarge: (items: Media[], index: number) => void }) {
  return (
    <div className="sy-mosaic" data-size={Math.min(3, items.length)}>
      {items.slice(0, 6).map((m, i) => (
        <button key={m.url} onClick={() => enlarge(items, i)} aria-label={"View " + m.name}>
          <img src={m.url} alt={m.name} />
          {i === 5 && items.length > 6 && <span>+{items.length - 6}</span>}
        </button>
      ))}
    </div>
  )
}

async function compare(sid: string, request: object) {
  // Saving and restoring can still be refreshing the editor's preview.
  // Only retry this read. Never replay a commit.
  for (let n = 0; ; n++) {
    try {
      return await post<Proof>(sid + "/adjust", request)
    } catch (e) {
      if (n >= 8 || !/preview busy/i.test(messageFor(e))) throw e
      await new Promise((resolve) => setTimeout(resolve, 130 + 95 * n))
    }
  }
}
function messageFor(error: unknown) {
  return error instanceof Error
    ? error.message
    : typeof error === "string"
      ? error
      : "That request didn’t finish. Try again."
}

function refreshEditor(shoot: string, frames: string[]) {
  window.dispatchEvent(new CustomEvent("studio:adjusted", { detail: { shoot, frames } }))
}

export function StudioChat({ shootId, frameId, shootName, workspace }: Props) {
  const sid = shootId || ""
  const nav = useNavigate()
  const location = useLocation()
  const key = useKey()
  const entry = new URLSearchParams(location.search).get("studio")
  const [open, show] = useState(entry === "chat" || entry === "full")
  const [wide, expand] = useState(entry === "full")
  const [mode, setMode] = useState<Mode>(
    !sid ? "card" : workspace === "edit" ? "edit" : workspace === "cull" ? "cull" : "story",
  )
  const [workflow, configure] = useState<Plan>()
  const [delivery, setDelivery] = useState<{ sid: string; draft: StudioExport }>()
  const [layout, setLayout] = useState<Plan>()
  const [lightingRequest, setLighting] = useState<{
    sid: string
    scope: LightingScope
    gallery?: GalleryScope
    corrections?: CorrectionRequest
    resume?: {job:string;view:GalleryView;protect?:boolean;faceOnly?:boolean}
    faceOnly?: boolean
    sourceScope?: "shortlist" | "stars"
    faces?: FaceMode
    set?: boolean
    group?: string[]
    kept?: boolean
    frame?: string
  }>()
  const lighting = lightingRequest?.sid === sid ? lightingRequest : undefined
  const [searchRequest, setSearch] = useState<{ sid: string; spec: RelatedSearch }>()
  const moments = searchRequest?.sid === sid ? searchRequest?.spec : undefined
  const [matchRequest, queueMatch] = useState<{ sid: string; plan: Plan }>()
  const [samples, setSamples] = useState<ColorCheck>()
  const colorSet = samples?.sid === sid ? samples : undefined
  const [balanceRequest, setBalance] = useState<BalanceRequest>()
  const balance = balanceRequest?.sid === sid ? balanceRequest : undefined
  const [detail, setDetail] = useState<AreaRequest>()
  const [paint, setPaint] = useState<Plan>()
  const [expression, setExpression] = useState<FullFrame>()
  const [repair, setRepair] = useState<{ frame: FullFrame; enabled: boolean }>()
  const [draft, mark] = useState(false)
  const [stageBusy, lock] = useState(false)
  const { level: defaultLevel, choose: selectLevel, error: levelError } = useGuidance()
  const file = useRef<HTMLInputElement>(null)
  const region = useRef<HTMLDivElement>(null)
  const called = useRef("")
  const [drop, dropping] = useState(false)
  const [refPhoto, setReference] = useState<Plan>()
  const [openingPart, setOpeningPart] = useState<Part>("all")
  const [agents, updateAgents] = useState<Session>()
  const [left, dock] = useState(false)
  const [menu, toggle] = useState(false)
  const [cloud, allow] = useState(false)
  const [connecting, connect] = useState(false)
  const [providerError, reportProvider] = useState("")
  const providerEpoch = useRef(0)
  useEffect(() => {
    let mounted = true
    const epoch = ++providerEpoch.current
    void api<{cloud:boolean}>("/studio/planner-mode").then(result => {
      if (mounted && epoch === providerEpoch.current) allow(result.cloud === true)
    }).catch(()=>{})
    return () => {mounted = false}
  }, [])
  async function setPlanner(next:boolean) {
    providerEpoch.current++
    connect(true)
    reportProvider("")
    see(undefined)
    if (!next) allow(false)
    try {
      const result = await post<{cloud:boolean}>("planner-mode",{cloud:next})
      allow(result.cloud)
      toggle(false)
    } catch {
      reportProvider("Couldn’t save this preference. Check the connection and try again.")
    } finally {connect(false)}
  }
  const [picker, browse] = useState(false)
  const [filter, search] = useState("")
  const [pin, attach] = useState<string>()
  const [busy, work] = useState("")
  const [searching, setSearching] = useState<AbortController>()
  const searchJob = useRef<AbortController | undefined>(undefined)
  useLayoutEffect(() => () => {
    searchJob.current?.abort()
    searchJob.current = undefined
  }, [sid])
  const [branchError, branchIssue] = useState("")
  const [capture, setCapture] = useState<Capture>()
  const [borrowing, pickLook] = useState<LookPicker>()
  const [shelf, showShelf] = useState<"list" | "reviews" | "edit" | SetupRequest | Entry>()
  const [{messages, past}, store] = useState<{messages: Bubble[], past: Turn[]}>({messages: [], past: []})
  const write = useCallback((action: (prev: Bubble[]) => Bubble[]) => {
    // Retain rich interactive cards only for recent turns. Older turns are inert text.
    store(state => {
      const next = action(state.messages)
      if (next === state.messages) return state
      const spill = Math.max(0, next.length - 40)
      return {
        messages: spill ? next.slice(spill) : next,
        past: spill ? state.past.concat(transcript(next.slice(0, spill))) : state.past,
      }
    })
  }, [])
  const turns = useMemo(() => past.concat(transcript(messages)), [past, messages])
  const book = useStudioConversations(sid, turns)
  const level = book.context.level || defaultLevel
  const [prompt, rememberDraft] = useState("")
  const [unsent, showUnsent] = useState(false)
  const [info, summary] = useState<Summary>()
  const openingShoot = useRef<Promise<[Summary, Story]> | undefined>(undefined)
  const openingColor = useRef<symbol | undefined>(undefined)
  const [story, curate] = useState<Story>()
  const pending = agents?.active && agents.shoot === sid ? agents.pending : []
  const [viewer, view] = useState<{ items: Media[]; index: number }>()
  const [rev, render] = useState(0)
  useLayoutEffect(() => () => {
    // A late summary belongs to the exact editor and chat that requested it.
    if (openingColor.current) {
      openingColor.current = undefined
      work("")
    }
  }, [open, sid, wide, mode, pin, frameId, viewer, picker])
  const [retryText, remember] = useState("")
  const [away, setAway] = useState(false)
  const input = useRef<HTMLTextAreaElement>(null)
  // WebKit can commit text between two renders before firing input. Leave the
  // live value with the text system. Only explicit reset/recall writes to it.
  function compose(value: string) {
    showUnsent(false)
    if (input.current) input.current.value = value
    rememberDraft(value)
  }
  const launcher = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const scroll = useRef(true)
  const last = messages.at(-1)
  const auditView = useRef<AuditView>(null)
  const [comparisonHost, setComparisonHost] = useState<HTMLDivElement | null>(null)
  const focused = pin ?? (wide && mode === "story" ? story?.frames[0]?.id : undefined) ?? frameId
  const active = info?.frames.find((f) => f.id === focused) ?? (wide ? info?.frames[0] : undefined)
  const lookStart = !messages.length && !past.length && !picker && (!wide || mode==="edit") &&
    !!active?.edited && !!book.context.examples.length && !book.context.blocked.length && !book.context.missing
  const inspectionFrame = active?.id ?? (!wide && !info ? focused : undefined)
  const chosen = wide && mode === "story" ? story?.frames.find((f) => f.id === active?.id) : undefined
  const context = active
    ? chosen && story
      ? storyPhoto(active, chosen, story)
      : shot(active, rev)
    : undefined
  const offer =
    last?.target === active?.id &&
    last?.type === "undo" &&
    last.proof?.token === info?.undo?.token &&
    last.plan?.intent === "adjust" &&
    !last.proof?.geometry &&
    !last.proof?.local &&
    !last.proof?.effect &&
    !last.plan.id &&
    !last.plan.afterExport &&
    last.plan.scope !== "shoot" &&
    last.plan.scope !== "group"
      ? last
      : undefined
  const [reviewEdit, setReviewEdit] = useState<ReviewEdit>()
  const critique =
    reviewEdit?.sid === sid &&
    reviewEdit?.token === last?.proof?.token &&
    last?.type === "apply" &&
    reviewEdit?.frame === active?.id
      ? reviewEdit
      : undefined
  const [compareRequest, setCompareRequest] = useState<{sid:string;chat:string;question:string;target?:string;focusSet?:"long"|"eyes"|"groups";named?:NamedBurst|{intent:"both"|"replace";id:string;revision:string}}>()
  const alternatives = compareRequest && compareRequest.sid === sid && compareRequest.chat === book.current.id ? compareRequest : undefined
  const [timeRequest,setTimeRequest]=useState<{sid:string;chat:string}>()
  const timeCheck = timeRequest && timeRequest.sid === sid && timeRequest.chat === book.current.id
  const [deliverySet, setDeliverySet] = useState<ShortlistState>()
  const shortlist = deliverySet && deliverySet.sid === sid && deliverySet.chat === book.current.id ? deliverySet : undefined
  const [brushPlan, setBrushPlan] = useState<BrushPlan>()
  const brushReview =
    brushPlan && brushPlan.sid === sid && brushPlan.chat === book.current.id ? brushPlan : undefined
  const [proofReview, checkSet] = useState<{ sid: string; proof: Proof; scanAll?: boolean; chat?: string }>()
  const proofSet =
    proofReview?.sid === sid && (proofReview.chat ? proofReview.chat === book.current.id :
      last?.proof?.token === proofReview?.proof.token && last?.type === "apply")
      ? proofReview?.proof
      : undefined
  const locked =
    !!capture ||
    !!borrowing ||
    !!shelf ||
    !!colorSet ||
    !!balance ||
    !!critique ||
    !!timeCheck ||
    !!alternatives ||
    !!shortlist ||
    !!brushReview ||
    !!proofSet ||
    !!busy ||
    draft ||
    stageBusy ||
    !!detail ||
    !!lighting ||
    !!moments
  const online = cloud && (key === "saved" || key === "session")
  // Returning to a photo or conversation must not restore a prior sharing grant
  // or accept a late response from the previous visit.
  const scopeKey = JSON.stringify([sid,book.current.id,active?.id,online,open,key])
  const visit = useMemo(()=>({scopeKey}), [scopeKey])
  const [seeing, see] = useState<typeof visit>()
  const vision = !!(open && online && active && seeing === visit)
  const contextKey = useRef<typeof visit | undefined>(visit)
  useLayoutEffect(()=>{
    contextKey.current = visit
    return ()=>{contextKey.current = undefined}
  },[visit])
  const hasStory = !!story?.frames.length
  function storyPhoto(frame: Frame, item: Choice, current: Story, caption = item.role): Media {
    const catalog = shot(frame, rev)
    return {
      ...catalog,
      url: storyUrl(sid, item, catalog.url),
      proof: !!item.proof,
      caption: item.proof ? current.edition + " · " + caption : caption,
    }
  }
  // The hidden editor would otherwise re-render its entire visible RAW strip
  // after each batch and undo, competing with the active comparison.
  const deferredEditor = useRef<{ shoot: string; frames: Set<string> } | undefined>(undefined)
  function notifyEditor(ids: string[]) {
    const queue = deferredEditor.current
    if (queue?.shoot === sid) ids.forEach((id) => queue.frames.add(id))
    else refreshEditor(sid, ids)
    render((n) => n + 1)
  }
  useLayoutEffect(() => {
    const node = region.current
    if (!open || !wide || !node?.parentElement) return
    const others = Array.from(node.parentElement.children).filter(
      (n): n is HTMLElement => n instanceof HTMLElement && n !== node && !n.inert,
    )
    const queue = { shoot: sid, frames: new Set<string>() }
    deferredEditor.current = queue
    others.forEach((n) => (n.inert = true))
    return () => {
      deferredEditor.current = undefined
      others.forEach((n) => (n.inert = false))
      if (queue.frames.size) refreshEditor(queue.shoot, [...queue.frames])
    }
  }, [open, wide, sid])
  const close = useCallback(() => {
    if (draft || stageBusy) return
    show(false)
    view(undefined)
    browse(false)
    toggle(false)
    requestAnimationFrame(() => launcher.current?.focus())
  }, [draft, stageBusy])
  function tools(proposal?: Plan, id = active?.id) {
    if (locked) return
    if (wide && proposal?.intent === "workflow") {
      configure(proposal)
      setMode("card")
      toggle(false)
      return
    }
    if (wide && proposal?.intent === "agents") {
      setMode("agents")
      toggle(false)
      return
    }
    close()
    nav("/assistant", {
      state: { shoot: sid, frame: id, from: location.pathname + location.search, proposal },
    })
  }
  const latest = useCallback(() => {
    const el = list.current
    if (el) {
      el.scrollTop = el.scrollHeight
      // On a short display, land at the top of the photo instead of cutting
      // off faces. Keep explicit scrolling and open fine-tuning controls alone.
      if (!wide) {
        const photo = el.querySelector(".sy-reply:last-child:has(.sy-takes,.sy-parts):not(:has(details[open])) .sy-wipe")
        if (photo) el.scrollTop += Math.min(0, photo.getBoundingClientRect().top - el.getBoundingClientRect().top - 6)
      }
    }
    scroll.current = true
    setAway(false)
  }, [wide])
  useLayoutEffect(() => {
    if (open && scroll.current) latest()
  }, [open, messages, busy, latest, picker, viewer])
  const followReview = !!last?.cullAudit || (wide && last?.type === "apply" && (last.proof?.takes?.length ?? 0)>1)
  useLayoutEffect(() => {
    const thread = list.current
    if (!followReview || !open || viewer || !thread) return
    // A compact window can leave Apply below the fold. Follow the bottom
    // only when the photographer was already there, never a scrolled history.
    const observer = new ResizeObserver(() => {
      if (scroll.current && !thread.querySelector(".sy-take-controls[open],.sy-cull-check details[open]")) latest()
    })
    observer.observe(thread)
    const log = thread.querySelector('[role="log"]')
    if (log) observer.observe(log)
    return () => observer.disconnect()
  }, [followReview, open, latest, viewer])
  const sceneReview = !!last?.scene || !!last?.returning
  useLayoutEffect(() => {
    const thread = list.current
    if (!sceneReview || !open || !thread) return
    // Only follow the live review on a resize. Reading older replies or
    // scrolling through the thumbnails should never snap the thread back.
    const observer = new ResizeObserver(() => {
      const grid = thread.querySelector(".sy-scenes")
      if (!grid) return
      const card = grid.getBoundingClientRect()
      const area = thread.getBoundingClientRect()
      if (card.top < area.bottom && card.bottom > area.bottom) latest()
    })
    observer.observe(thread)
    return () => observer.disconnect()
  }, [sceneReview, open, wide, latest])
  useEffect(() => {
    if (!open) return
    if (!viewer && !picker) input.current?.focus({ preventScroll: true })
    let live = true
    if (sid) {
      const context = Promise.all([api<Summary>("/studio/" + sid + "/summary"), api<Story>("/studio/" + sid + "/story")])
      openingShoot.current = context
      void context
        .then(([data, current]) => {
          if (live) {
            summary(data)
            curate(current)
          }
        })
        .catch((e) => {
          if (live) write((prev) => prev.concat({ text: messageFor(e) }))
        })
        .finally(() => {
          if (openingShoot.current === context) openingShoot.current = undefined
        })
    }
    return () => {
      live = false
      openingShoot.current = undefined
    }
  }, [open, sid, viewer, picker, write])
  useEffect(() => {
    if (!sid && !open) return
    let active = true
    async function check() {
      try {
        const state = await api<Session>("/studio/agents")
        if (active) updateAgents(state)
      } catch {
        /* Remain usable offline. */
      }
    }
    void check()
    const timer = setInterval(check, open && mode === "agents" ? 1800 : 6500)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [sid, open, mode])
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if (
        (e.metaKey || e.ctrlKey) &&
        e.shiftKey &&
        e.code === "KeyJ" &&
        !document.querySelector("dialog[open],[aria-modal=true]")
      ) {
        e.preventDefault()
        if (open && wide) close()
        else {
          show(true)
          expand(true)
        }
      }
    }
    window.addEventListener("keydown", shortcut)
    return () => window.removeEventListener("keydown", shortcut)
  }, [open, wide, close])
  function append(msg: Bubble) {
    write((prev) => [...prev, msg])
  }
  function goto(index: number) {
    if (viewer) view({ ...viewer, index: Math.max(0, Math.min(viewer.items.length - 1, index)) })
  }
  function startChat(row: Entry, events: Turn[] = [], temporary = false, frame?: string) {
    showShelf(undefined)
    scroll.current = true
    book.begin(row, events, temporary)
    branchIssue("")
    store({past: events, messages: []})
    setReference(undefined)
    setOpeningPart("all")
    queueMatch(undefined)
    see(undefined)
    remember("")
    compose("")
    if (frame && info?.frames.some(f=>f.id===frame)) {
      attach(frame)
      if (wide) setMode("edit")
    } else if (!wide) attach(undefined)
    toggle(false)
    view(undefined)
    browse(false)
    search("")
    input.current?.focus()
  }
  async function reset() {
    try {
      const { setup } = await book.sync()
      const parent = setup.project ? book.context.project : book.context.agent
      startChat(parent ? withParent(parent) : fresh())
    } catch {
      input.current?.focus()
    }
  }
  async function branch(through:number) {
    if (locked || book.temporary) return
    toggle(false)
    work("Starting a new conversation")
    try {
      const {events,...copy}=await book.branch(through)
      startChat(copy,events,false,copy.frame)
    } catch (e) {
      branchIssue(messageFor(e))
    } finally { work("") }
  }
  function openShelf(edit = false) {
    toggle(false)
    showShelf(edit ? "edit" : "list")
  }
  async function reopenVersions(turn: Turn, through: number, choice: VersionChoice = {}, prompt?: string) {
    if (locked || !turn.versions || !sid) return
    const reject = (issue: string) => {
      if (last?.type === "apply" && last.proof) amendPreview(last, { reviewError: issue })
      else branchIssue(issue)
    }
    if (last?.returning || last?.group || (last?.type && !["done", "retry", "undo"].includes(last.type))) {
      reject("Finish or dismiss the current proposal before opening saved versions.")
      return
    }
    const target = turn.frame
    const frame = info?.frames.find((f) => f.id === target)
    if (!target || !frame?.edited || frame.pick === -1 || frame.misfire) {
      reject("The original photo is unavailable. Choose another comparison.")
      return
    }
    const selected = chooseComparison(turn.versions, choice)
    if (typeof selected === "string") {
      reject(selected)
      return
    }
    if (book.temporary || book.context.missing || book.context.blocked.length) {
      reject("Check the saved conversation and its instructions before comparing.")
      return
    }
    branchIssue("")
    work("Checking " + turn.versions.takes.length + " versions")
    scroll.current = true
    try {
      await book.checkBrief()
      const { id, version } = await book.sync()
      const before = await snapshotOf(frame)
      const response = (await compare(sid, {
        action: "reopenVersions",
        id,
        version,
        through,
        frame: target,
        take: selected.take,
        preserve: book.context.preserve,
      })) as Proof & { comparisons?: Record<number, string> }
      const { comparisons, ...proof } = response
      const images = { ...comparisons, [selected.take]: proof.proof }
      if (
        !proof.token ||
        proof.count !== 1 ||
        proof.total !== 1 ||
        proof.frames[0] !== target ||
        !proof.takes ||
        proof.takes.length !== turn.versions.takes.length ||
        proof.take !== selected.take ||
        proof.takes.some((_, i) => !images[i + 1])
      )
        throw Error("The comparison is incomplete. Open these versions again.")
      const plan: Plan = {
        intent: "adjust",
        target,
        scope: "frame",
        changes: proof.takes[selected.take - 1],
        preserve: proof.preserve,
      }
      const next: Bubble = {
        type: "apply",
        target,
        before,
        proof,
        plan,
        reopened: true,
        readingVersions: !prompt,
        text: prompt ? "Versions reopened · " + frame.filename : "",
        variations: { trail: [selected.against], images, against: selected.against },
        ...(await carryMeter(undefined, proof.token, target)),
      }
      // Keep approval and comparison state in this session only.
      attach(target)
      if (wide) setMode("edit")
      if (prompt) {
        compose("")
        remember(prompt)
      }
      toggle(false)
      if (prompt) write((prev) => [...prev, { question: prompt, text: "", target }, next])
      else append(next)
    } catch (e) {
      reject(messageFor(e))
    } finally {
      work("")
    }
  }
  function repreview(turn: Turn, query = "Preview these changes on this photo") {
    if (!active || !turn.changes) {
      append({text:"Choose a photo and a saved preview first."})
      return
    }
    if (book.context.missing || book.context.blocked.length) {
      append({text:"Check your chat settings before reusing this preview."})
      return
    }
    void send(query, {intent:"adjust", scope:"frame", target:active.id, changes:turn.changes, preserve:book.context.preserve})
  }
  async function tryLook(index: number, query = index < 0 ? "Preview my look" : "Match example " + (index+1), part: Part="all", extra:string[] = [], set?: MatchSet) {
    if (locked) return
    if (last?.returning) {
      amendPreview(last, {returning:chooseStyle(last.returning,{kind:"brief",index},book.context.examples)})
      return
    }
    if (!active) {
      append({text: sid ? "Choose a photo to preview this look." : "Open a shoot to preview this look."})
      if (sid) browse(true)
      return
    }
    work("Reading your look")
    try {
      const plan = await lookPlan(book, sid, active.id, index, !!set)
      if (set) Object.assign(plan, set, {briefSet:true})
      plan.matchPart=part
      plan.preserve=protection([...(plan.preserve || []),...extra])
      if (wide) setMode("edit")
      await send(query, plan)
    } catch (e) {
      append({text:messageFor(e)})
    } finally { work("") }
  }
  async function load() {
    const data = await api<Summary>("/studio/" + sid + "/summary")
    summary(data)
    return data
  }
  async function changed(ids: string[]) {
    notifyEditor(ids)
    await load()
  }
  async function matchPhoto(photo: File) {
    if (locked || !sid) return
    work("Reading the reference on this Mac")
    try {
      if (!["image/jpeg", "image/png", "image/webp"].includes(photo.type) || photo.size > 32 * 1024 * 1024)
        throw Error("Choose a JPEG, PNG or WebP under 32 MB.")
      const image = await createImageBitmap(photo)
      const canvas = document.createElement("canvas")
      try {
        if (Math.min(image.width, image.height) < 220) throw Error("Choose a larger reference photo.")
        const scale = Math.min(1, 1500 / Math.max(image.width, image.height))
        canvas.width = Math.round(image.width * scale)
        canvas.height = Math.round(image.height * scale)
        const ctx = canvas.getContext("2d")
        if (!ctx) throw Error("Couldn’t read this reference.")
        ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
      } finally {
        image.close()
      }
      await matchReference({ image: canvas.toDataURL("image/jpeg", 0.92).split(",")[1] })
    } catch (e) {
      if (last?.returning) amendPreview(last, { returning: { ...last.returning, issue: messageFor(e) } })
      else append({ text: messageFor(e) })
    } finally {
      work("")
    }
  }
  function referenceUrl(p: Plan) {
    return p.referenceFrame ? renderUrl(p.referenceFrame, "after", rev) : refUrl(p.referenceId!)
  }
  async function matchReference(source: Partial<Plan>) {
    if (last?.returning) {
      if (locked) return
      const choice = source.image
        ? { image: source.image }
        : source.referenceFrame
          ? { referenceFrame: source.referenceFrame }
          : source.referenceId
            ? { referenceId: source.referenceId }
            : undefined
      if (!choice) return
      scroll.current = true
      view(undefined)
      amendPreview(last, { returning: chooseStyle(last.returning, { kind: "photo", ...choice }, []) })
      return
    }
    const matchPart = lookStart ? openingPart : "all"
    const plan = { ...source, intent: "adjust", control: "reference", scope: "frame", strength: 70, matchPart }
    setReference(plan)
    view(undefined)
    if (last?.plan?.intent === "group" && !last.group) {
      await send("Use this reference", { ...last.plan, ...source })
      return
    }
    if (prompt.trim()) {
      const scoped = scopedMatch(prompt)
      if(scoped?.reference) {
        compose("")
        await send(prompt,{...plan,...scoped.set,briefSet:true,matchPart:scoped.part,preserve:scoped.extra})
        return
      }
      const match = selectiveRequest(prompt)
      const part = match?.part ?? partReply(prompt)
      const extra = match?.extra ?? keepClause(prompt)
      if (part || extra || ambiguousMatch(prompt)) {
        if ((!part && !extra) || (match && !match.reference)) {
          append({text:"I added the reference. Choose just the light, just the color or the full look before matching it."})
          return
        }
        if (!active) {
          setReference({...plan, matchPart:part,preserve:extra})
          browse(true)
          return
        }
        compose("")
        return send(prompt,{...plan,matchPart:part,preserve:extra,target:active.id})
      }
      const parsed = await askStudio(prompt, false)
      if (parsed.intent === "group") {
        compose("")
        await send(prompt, { ...parsed, ...source })
        return
      }
    }
    if (!active) {
      append({ text: "Choose the photo to edit, then click Match this look." })
      browse(true)
      return
    }
    await send(matchPart === "all" ? "Match this look" : "Match only the "+matchPart+" from this reference", plan)
  }
  async function point(plan: Plan) {
    if (plan.intent === "layout") {
      setLayout(plan)
      return
    }
    if (!plan.target) return
    if (plan.control === "blink" || plan.control === "expression") {
      const [frame, settings] = await Promise.all([
        api<FullFrame>("/frames/" + plan.target),
        api<{ blinkfix_enabled: boolean }>("/settings"),
      ])
      if (frame.blink_patch) {
        append({ text: "This photo already has a face repair. You can review it in Choose." })
        return
      }
      if (plan.control === "expression") setExpression(frame)
      else setRepair({ frame, enabled: !!settings.blinkfix_enabled })
    } else setPaint(plan)
  }
  function refreshFlags() {
    window.dispatchEvent(new CustomEvent("studio:flags", { detail: { shoot: sid } }))
  }
  async function repairEyes(choices: Record<string, string>) {
    if (!repair || locked) return
    const id = repair.frame.id
    work("Checking the faces")
    try {
      if (!repair.enabled)
        await api("/settings", { method: "PUT", body: JSON.stringify({ blinkfix_enabled: true }) })
      const { job_id } = await api<{ job_id: string }>("/shoots/" + sid + "/frames/" + id + "/blinkfix", {
        method: "POST",
        body: JSON.stringify(choices),
      })
      const { result } = await waitJob(job_id)
      if (!result?.ok || !result?.proof || !result?.patch_id)
        throw Error(String(result?.message || "I couldn’t find a close enough match."))
      append({
        text: "Check the eyes and edges. The original is safe. This repair won’t carry into Lightroom.",
        images: [{ url: "/engine" + result.proof, name: "Eye repair" }],
        type: "restoreEyes",
        patch: String(result.patch_id),
        target: id,
      })
      refreshFlags()
      await changed([id])
    } catch (e) {
      append({ text: messageFor(e) })
    } finally {
      work("")
      setRepair(undefined)
    }
  }
  async function snapshotOf(current: Frame) {
    const url = renderUrl(current.id, "after", rev)
    const response = await fetch(url, { cache: "no-store" })
    if (!response.ok) throw Error("I couldn’t load the current edit. Reopen the photo to compare.")
    const snapshot = await new Promise<string>((resolve, reject) => {
      const r = new FileReader()
      r.onload = () => resolve(String(r.result))
      r.onerror = () => reject(Error("Couldn’t open the current preview."))
      void response
        .blob()
        .then((blob) => r.readAsDataURL(blob))
        .catch(reject)
    })
    return { url: snapshot, name: current.filename, id: current.id }
  }

  async function carryMeter(previous: Analysis | undefined, token: string, frame: string) {
    if (!previous && (!book.context.histogram || book.context.missing)) return {}
    try {
      const analysis = await post<Analysis>(sid + "/adjust", { action: "histogram", token, frame })
      return { histogram: { ...analysis, view: previous?.view, end: previous?.end, explain: previous?.explain } }
    } catch {
      // A missing measurement must never leave the old frame’s graph on screen.
      return {
        histogram: undefined,
        reviewError: "I couldn’t measure this preview. Ask for its histogram again.",
      }
    }
  }
  async function changeExample(id: string) {
    const prior = last?.proof
    const row = info?.frames.find((f) => f.id === id)
    if (
      !last?.plan ||
      last.type !== "apply" ||
      !prior?.samples?.length ||
      !prior.frames.includes(id) ||
      !row ||
      locked
    )
      return
    work("Checking another photo")
    try {
      const result = await compare(sid, { action: "sample", frame: id, token: prior.token })
      const before = await snapshotOf(row)
      const next = {
        ...last,
        refine: undefined,
        areaNote: undefined,
        before,
        target: id,
        plan: { ...last.plan, target: id },
        proof: { ...prior, ...result },
        variations: last.variations ? { trail: last.variations.trail, images: {} } : undefined,
        reviewError: undefined,
        ...(await carryMeter(last.histogram, prior.token, id)),
      }
      write((prev) => (prev.at(-1) === last ? [...prev.slice(0, -1), next] : prev))
      attach(id)
      if (wide) setMode("edit")
    } catch (e) {
      write((prev) =>
        prev.at(-1) === last ? [...prev.slice(0, -1), { ...last, reviewError: messageFor(e) }] : prev,
      )
    } finally {
      work("")
    }
  }

  async function enrich(data: Summary, plan: Plan, frame?: string,
    proofVersions?: Awaited<ReturnType<typeof borrowPlan>>["proofVersions"]): Promise<Bubble> {
    const { scope = "frame", control = "Exposure2012", delta = 0.2 } = plan
    let current = data.frames.find((f) => f.id === frame)
    if (!current) return { text: "Attach an example from the shoot so I can show you the change first." }
    if (current.misfire || current.pick === -1) return { text: "Choose a photo you’re keeping first." }
    if (!current.edited && plan.sourceScope?.startsWith("added:"))
      throw Error("An edit changed. Review the additions again.")
    if (!current.edited && plan.control !== "blink" && plan.control !== "expression") {
      const batch = await post<CheckPlan>(sid + "/action", {
        action: "preview",
        scope: "group",
        kind: "starter",
        group: [current.id],
      })
      if (!batch.eligible)
        return { text: "I left this photo alone. Check for existing edits or choose another photo." }
      return {
        batch,
        text: "Start with a first edit on this Mac. Your original stays safe.",
        type: "edit",
        target: frame,
        plan,
        images: [shot(current, rev)],
      }
    }
    if (plan.intent === "startFrame")
      return { text: "Your photo is ready to edit.", target: frame, type: "done" }
    if (plan.intent === "point") {
      return {
        text:
          control === "psd"
            ? "Save an editable copy with separate layers."
            : control === "soften"
              ? "Keep the eyes and lips sharp. Check the skin at a larger size."
              : control === "filter"
                ? "Choose a look and adjust its strength."
                : control === "blemish"
                  ? "Brush only the mark, then compare before saving."
                  : control === "dust"
                    ? "Check each suggested spot. Select only the marks you want to remove."
                    : control === "denoise"
                      ? "Compare the fine detail and adjust the strength before saving a copy."
                      : control === "expression"
                        ? "Choose another expression from the same person in this burst. Check the result before saving."
                        : control === "blink"
                          ? "Choose a frame of the same person with open eyes. I’ll change just the eyes."
                          : control === "erase"
                            ? "Brush over the distraction. Check the preview, then save a separate copy."
                            : control === "cutout"
                              ? "Check the edges before saving a copy without the background."
                              : "Check the larger photo before saving a separate copy.",
        type: "point",
        target: frame,
        plan: { ...plan, target: frame },
      }
    }
    const fromLook = control === "profile" || control === "reference"
    if (fromLook && (book.context.missing || book.context.blocked.length)) {
      return {text:book.context.missing ? "Restore the linked project or assistant before previewing its look." :
        "I couldn’t tell which settings to keep. Open chat settings and clarify the instruction before matching."}
    }
    const held = protection([...(plan.preserve || []), ...(fromLook ? book.context.preserve : [])],plan.matchPart)
    if (plan.borrowed) await book.checkBrief(plan.borrowed.layers)
    const proof = await compare(sid, {
      action: "preview",
      ...(held.length ? {preserve:held} : {}),
      frame,
      scope,
      group: plan.group,
      storyVersion: plan.storyVersion,
      sourceScope: plan.sourceScope,
      perPhoto: plan.perPhoto,
      proofVersions,
      ...(plan.changes
        ? { changes: plan.changes }
        : {
            control,
            delta,
            image: plan.image,
            profileId: plan.profileId,
            revision: control === "history" ? plan.version : undefined,
            referenceFrame: plan.referenceFrame,
            referenceId: plan.referenceId,
            strength: plan.strength,
            extras: plan.extras,
          }),
    })
    if (scope === "group" && !plan.borrowed) attach(proof.sample || frame)
    if (scope === "group" && proof.sample && proof.sample !== frame) {
      const sample = data.frames.find((f) => f.id === proof.sample)
      if (!sample || !proof.frames.includes(sample.id))
        throw Error("Check the group again to choose an example.")
      frame = sample.id
      current = sample
      plan = { ...plan, target: frame }
    }
    const before = await snapshotOf(current)
    const steps = Object.entries(changesFor(proof)).map(([k, v]) => preference(k, v, level === "quiet"))
    const edits = steps.slice(0, level === "quiet" ? 10 : 3).join(" · ")
    const description =
      control === "history"
        ? "Before “" + plan.name + "” · this photo only. " + inWords(proof.restored || [])
        : control === "profile"
          ? plan.name + " · " + (plan.strength || 100) + "%"
          : control === "reference"
            ? plan.matchPart==="light" ? "Matched the lighting." : plan.matchPart==="color" ? "Matched the color." : held.length ? "Matched the reference." : "A closer match for light and color."
            : proof.geometry
              ? control === "crop"
                ? "A tighter crop. Check the edges."
                : "Level the photo. Check the horizon."
              : plan.answer || edits || labels[control]
    return {
      text:
        (scope !== "frame" && control === "reference" ? description.replace(/\.$/,"") : description) +
        (scope === "frame" || control === "profile" ? "" : " · " + scopes[scope]) +
        "\n" +
        (control === "reference" && level === "quiet" ? edits + "\n" : "") +
        (proof.weak ? "These photos are quite different. I kept the change small. " : "") +
        (scope !== "frame"
          ? (proof.count === proof.total
              ? asCount(proof.count) + " ready. "
              : proof.count + " of " + proof.total + " ready. ") +
            Object.entries(proof.skipped)
              .filter(([, n]) => n)
              .map(
                ([k, n]) =>
                  n +
                  " " +
                  ({
                    protected: "already adjusted",
                    weak: "uncertain",
                    unavailable: "unavailable",
                    unchanged: "unchanged",
                  }[k] || k),
              )
              .join(" · ") +
            (Object.values(proof.skipped).some(Boolean) ? ". " : "")
          : "") +
        (proof.local ? "This stays in Studio. Lightroom won’t see it. " : "") +
        (plan.afterExport ? "Review the export after applying. " : "") +
        (level === "guided"
          ? wide
            ? "Use Before to check the difference."
            : "Slide across to compare."
          : ""),
      plan,
      proof,
      target: frame,
      type: "apply",
      ...(await carryMeter(last?.type === "apply" ? last.histogram : undefined, proof.token, frame!)),
      before,
    }
  }
  function findPhotos(text: string, grouping = false) {
    return searchLocally(sid + "/find", { text, grouping }, (_, result) => result as Found)
  }
  async function searchLocally<T>(path: string, body: object, finish: (id: string, result: unknown) => T | Promise<T>) {
    const control = new AbortController()
    searchJob.current = control
    setSearching(control)
    let id: string | undefined
    try {
      id = (await post<{job_id:string}>(path, body)).job_id
      if (control.signal.aborted) throw Error("Cancelled")
      const job = await waitJob(id, (j) => {
        if (!control.signal.aborted) work(j.message || "Searching previews")
      }, control.signal)
      if (control.signal.aborted) throw Error("Cancelled")
      const answer = await finish(id, job.result)
      if (control.signal.aborted) throw Error("Cancelled")
      return answer
    } catch (e) {
      if (!control.signal.aborted) throw e
      if (id) void cancelJob(id).catch(() => {})
      if (searchJob.current !== control) throw new DOMException("Cancelled", "AbortError")
      throw Error("Search stopped. No edits were made.")
    } finally {
      if (searchJob.current === control) searchJob.current = undefined
      setSearching(active => active === control ? undefined : active)
    }
  }
  async function findGroup(title: string, group: string[]) {
    const found = await findPhotos(title, true)
    const ids = new Set(found.matches.map((f) => f.id))
    return {
      group: group.filter((id) => ids.has(id)),
      missing: found.missing,
      scene: receptionReview(title, group, found.matches),
    }
  }
  async function present(plan: Plan, query: string, selected?: string): Promise<Bubble> {
    const { intent } = plan
    if (wide && !draft && sid && (intent === "cull" || intent === "cullStatus")) setMode("cull")
    if (intent === "cullStatus") {
      if (!sid) return { text: "Open a shoot to check its culling results." }
      const status = await api<Parameters<typeof cullReport>[0]>("/studio/" + sid + "/cull-status")
      return { text: cullReport(status) }
    }
    if (intent === "help" && plan.answer) return { text: plan.answer }
    if (intent === "looks") {
      const lib = await api<Library>("/studio/looks")
      return {
        text: lib.photos.length
          ? asCount(lib.photos.length) + " are saved on this Mac. Open one to match its look."
          : "Choose finished edits from your portfolio to start a Look Library.",
        images: lib.photos.map((p, i) => ({
          url: refUrl(p.id),
          referenceId: p.id,
          name: "Reference " + (i + 1),
          caption: p.page,
        })),
        recipe: plan,
      }
    }
    if (intent === "workflow" || intent === "agents")
      return {
        text:
          intent === "workflow"
            ? "Verify two copies, then " +
              (steps[plan.mode || "import"] || "import").toLowerCase() +
              ((plan.mode || "").includes("story") ? " · " + plan.count + " frames" : "") +
              ". Choose the destinations before running."
            : "Share one shoot temporarily or keep library access on. You control what gets applied.",
        recipe: plan,
      }
    const links: Record<string, [string, string]> = {
      settings: ["Settings", "/settings"],
      profile: ["Portrait profiles", "/review"],
      styles: ["Presets", "/styles"],
      import: ["Import photos", "/import"],
    }
    if (links[intent]) return { text: "Continue in " + links[intent][0] + ".", link: links[intent] }
    if (!sid)
      return {
        text: "Import a folder to work with photos. You can set up your references or a workflow now.",
        link: ["Import photos", "/import"],
      }
    const data = await load()
    if (plan.briefSet || (plan.profileSet && plan.control === "profile")) {
      const scope = plan.scope
      const available = data.frames.filter((r) => r.pick !== -1 && !r.misfire &&
        (!plan.briefSet || (!!r.edited && r.id !== plan.referenceFrame && r.id !== plan.exclude)))
      if (plan.briefSet && !available.length) return {text:"Choose a set with edited photos other than the reference first."}
      const byId = new Set(available.map((r) => r.id))
      let group: string[]
      let scene: Scene | undefined
      let version: number | undefined
      let note = ""
      if (scope === "story") {
        const current = await api<Story>("/studio/" + sid + "/story")
        curate(current)
        if (!current.frames.length)
          return { text: "Build a story first, then try this look.", recipe: { intent: "story", count: 40 } }
        group = current.frames.map((r) => r.id).filter((id) => byId.has(id))
        version = current.version
        if (current.edition) note = "The look starts from catalog edits. Saved story proofs stay as they are."
      } else if (scope === "group" && plan.group) {
        if (plan.group.some((id) => !byId.has(id)))
          throw Error("The proposed photos changed. Review the request again.")
        group = plan.group
      } else if (scope === "group" && plan.section) {
        const found = await findGroup(
          plan.section,
          available.map((r) => r.id),
        )
        group = found.group
        scene = found.scene
        if (plan.briefSet && !group.length) {
          // No visual evidence. Offer explicit individual selection, never a broad preview.
          return {
            text: "I couldn’t confidently identify “" + plan.section + "”. Choose from the edited photos below." +
              (found.missing ? " " + found.missing + " unavailable." : ""),
            group: true,
            plan: {...plan, briefSet: false, manualGroup:true, reviewSet:true, group: [...byId]},
          }
        }
        note =
          (scene ? "" : "These are visual estimates. Check the matches.") +
          (found.missing ? " " + found.missing + " unavailable." : "")
      } else if (scope === "shoot" || scope === "shortlist" || scope === "stars") {
        group = available
          .filter((r) => scope === "shoot" || (scope === "shortlist" ? r.pick === 1 : r.rating === 5))
          .map((r) => r.id)
      } else throw Error("Choose a specific set first.")
      if (!group.length) return { text: "No matching photos to review. Try a different set." }
      const sourceScope = scope === "story" || scope === "shortlist" || scope === "stars" ? scope : undefined
      return {
        text: [
          [plan.name || (plan.control === "reference" ? "Reference" : "Your instructions"),
           plan.matchPart === "light" ? "Light only" : plan.matchPart === "color" ? "Color only" : "",
           plan.strength ? plan.strength + "%" : "", scene ? "" : plan.section || scopes[scope]].filter(Boolean).join(" · "),
          plan.briefSet && !scene ? "Review edited photos only." : "", note,
        ].filter(Boolean).join("\n"),
        group: true,
        scene,
        plan: { ...plan, profileSet: false, reviewSet: !!plan.briefSet, briefSet:false, sourceScope, storyVersion: version, group: scene?.picked ?? group, scope: "group" },
      }
    }
    if (plan.reviewSet && plan.group?.length)
      return { text: plan.editRevision && plan.changes
        ? Object.entries(plan.changes).map(([k, v]) => preference(k, v, level === "quiet")).join(" · ")
        : "Review the proposed photos before continuing.", plan, group: true }
    if (intent === "layout")
      return {
        type: "point",
        text: "Choose your photos, then check the layout and dimensions before saving a copy.",
        plan: { ...plan, query: plan.query || query, target: selected },
      }
    if (intent === "delivery" && plan.delivery) {
      if (plan.id && plan.group?.length && plan.scope === "group") {
        return {
          text: "Check these " + asCount(plan.group.length) + " before exporting. You can leave photos out.",
          plan,
          group: true,
        }
      }
      if (plan.section && plan.scope === "group") {
        const { group, missing, scene } = await findGroup(
          plan.section,
          data.frames.filter((f) => !!f.edited && f.pick !== -1 && !f.misfire).map((f) => f.id),
        )
        return {
          text:
            (group.length
              ? group.length + " possible matches for “" + plan.section + "”."
              : "No clear matches among edited photos. Choose the photos below.") +
            (missing ? " " + missing + " unavailable." : ""),
          scene,
          plan: { ...plan, group: scene?.picked ?? group },
          group: true,
        }
      }
      return { text: "Export copies", target: selected, delivery: plan }
    }
    if (intent === "history") {
      const frame = data.frames.find((f) => f.id === selected)
      if (!frame) return { text: "Choose a photo to see its history." }
      const history = await api<Timeline>("/studio/" + sid + "/history/" + frame.id)
      return {
        text:
          frame.filename +
          (plan.mode === "exports" && !history.exports.length
            ? " · No matching completed export in recent receipts."
            : ""),
        history,
        target: frame.id,
      }
    }
    if (intent === "profiles") {
      const frame = data.frames.find((f) => f.id === selected)
      const source = plan.id ? undefined : refPhoto
      const reference = source?.image || source?.referenceId ? source : undefined
      const proof =
        !plan.id &&
        selected &&
        last?.target === selected &&
        last.proof?.proposed &&
        (last.type === "apply" || last.type === "undo")
          ? last.proof.token
          : undefined
      return {
        text: plan.mode === "create" ? "Save a reusable look" : "Studio profiles",
        profiles: { plan, frame, proof, reference },
        target: selected,
      }
    }
    if (intent === "mask")
      return { text: "Which part would you like to change?", masks: true, target: selected }
    if (intent === "group") {
      const title = plan.section || "shoot"
      let source: Plan | undefined = plan.referenceFrame || plan.image || plan.referenceId ? plan : refPhoto
      if (!source && selected && chosen?.proof && context && selected === chosen.id) {
        const response = await fetch(context.url)
        if (!response.ok) throw Error("Reopen your story reference.")
        const photo = await createImageBitmap(await response.blob())
        const canvas = document.createElement("canvas")
        canvas.width = photo.width
        canvas.height = photo.height
        canvas.getContext("2d")!.drawImage(photo, 0, 0)
        photo.close()
        source = {
          intent: "adjust",
          image: canvas.toDataURL("image/jpeg", 0.92).split(",")[1],
          exclude: selected,
        }
      }
      if (!source && selected && data.frames.some((f) => f.id === selected && f.edited))
        source = { intent: "adjust", referenceFrame: selected }
      if (!source)
        return {
          text:
            "Add a photo with the look you want, then I’ll find the " +
            (title === "shoot" ? "rest of the set" : title + " photos") +
            ".",
          plan,
        }
      const exclude = source.referenceFrame || source.exclude
      let group = data.frames.filter((f) => f.pick !== -1 && !f.misfire && f.id !== exclude).map((f) => f.id)
      let missing = 0
      let scene: Scene | undefined
      if (title !== "shoot") {
        const found = await findGroup(title, group)
        scene = found.scene
        missing = found.missing
        group = found.group
      }
      const next = {
        ...source,
        intent: "adjust",
        control: "reference",
        strength: source.strength || 70,
        scope: "group",
        group: scene?.picked ?? group,
        exclude,
        section: title,
      }
      return {
        text:
          (title === "shoot"
            ? "Check the set before I match the look."
            : group.length
              ? "I found " + group.length + " possible matches for “" + title + "”. Check the group first."
              : "No clear matches. Choose the photos below.") +
          (missing ? " " + missing + " unavailable." : ""),
        scene,
        plan: next,
        group: true,
      }
    }
    if (intent === "taste") {
      const prior = messages
        .slice()
        .reverse()
        .find((b) => b.type === "undo" && b.proof?.proposed && b.proof.token === data.undo?.token)
      return {
        text: "Choose what you’d like to remember.",
        remember: true,
        target: prior?.target,
        proof: prior?.proof,
      }
    }
    if (intent === "advice") {
      if (!selected) return { text: "Choose a photo for me to check." }
      const tip = await api<Tip>("/studio/" + sid + "/next/" + selected)
      return { text: tip.text, suggestion: tip, target: selected }
    }
    if (["finish", "cull", "starter"].includes(intent)) {
      if (plan.scope === "scene" || (intent === "finish" && plan.scope === "frame")) {
        if (wide) setMode("finish")
        return {
          text: "Choose which photos to send to Lightroom. Files with existing edits will be skipped.",
          link: ["Finish in Lightroom", "/shoots/" + sid + "/write"],
        }
      }
      const scope = plan.scope || "shoot"
      const batch = await post<CheckPlan>(sid + "/action", {
        action: "preview",
        scope,
        kind: intent,
        group: plan.group,
        starterReceipt: intent === "starter" ? plan.starterReceipt : undefined,
        sourceScope: plan.sourceScope,
        storyVersion: plan.storyVersion,
      })
      if (intent === "starter" && scope === "group" && !batch.eligible && plan.control === "profile") {
        const ready = data.frames.find((f) => f.edited && plan.group?.includes(f.id))
        if (ready) return present({ ...plan, intent: "adjust", target: ready.id }, query, ready.id)
      }
      const doing =
        intent === "finish"
          ? "Save editing settings beside each original. Close Lightroom first or back up newer changes in its catalog. Story previews, face swaps and retouching stay here." + brushSummary(batch.faceBrushes) + colorSummary(batch.lightroomColor) + colorAdvice(batch.colorReview)
          : intent === "starter"
            ? plan.control === "reference"
              ? "Create missing first edits, then preview the reference look. Undoing the match keeps those first edits."
              : plan.changes && plan.query
                ? "Create missing first edits, then preview your adjustment. Undoing it keeps the first edits."
                : "Give photos a first edit. Existing edits stay as they are."
            : "Culling replaces automatic flags and ratings and clears shortlist undo. Manual choices stay in place."
      const skips = skippedFiles(batch)
      return {
        text:
          scopes[scope] +
          " · " +
          batch.eligible +
          " of " +
          asCount(batch.total) +
          " ready. " +
          (skips.length ? "Skipping " + skips.join(", ") + ". " : "") +
          "\n" +
          doing,
        type: batch.eligible ? "batch" : undefined,
        plan: { ...plan, scope },
        batch,
        link: intent === "finish" ? ["Review the files", "/shoots/" + sid + "/write"] : undefined,
      }
    }
    if (intent === "swap") {
      const old = story?.frames.find((f) => f.id === plan.target),
        a = data.frames.find((f) => f.id === plan.target),
        b = data.frames.find((f) => f.id === plan.replacement)
      if (!old || !a || !b || !story || story.version !== plan.version)
        throw Error("That story has changed. Compare the photos again.")
      return {
        text: "Replace " + a.filename + " with " + b.filename + " in your story? Your ratings stay the same.",
        type: "swap",
        plan,
        images: [storyPhoto(a, old, story), shot(b, rev)],
      }
    }
    if (intent === "storyFrame") {
      const frame = data.frames.find((f) => f.id === selected)
      if (!frame) return { text: "Attach a story photo with + to see how it fits." }
      const saved = await api<Story>("/studio/" + sid + "/story")
      curate(saved)
      const position = saved.frames.findIndex((f) => f.id === frame.id)
      const item = saved.frames[position]
      const recipe = { intent: "story", count: saved.frames.length || 40 }
      if (!item)
        return {
          text: saved.frames.length
            ? frame.filename + " isn’t in the current story. Open a story frame to compare nearby photos."
            : "There’s no story yet. Build a draft to compare moments from this shoot.",
          images: [shot(frame, rev)],
          recipe,
        }
      const indexed = new Map(data.frames.map((f) => [f.id, f]))
      const nearby = item.alternates
        .flatMap((other) => {
          const row = indexed.get(other.id)
          return row && row.pick !== -1 && !row.misfire
            ? [storyPhoto(row, other, saved, "Nearby · " + other.role)]
            : []
        })
        .slice(0, 5)
      const origin = item.swapped
        ? "A swap during review brought this frame into the story."
        : "The draft chose it from this part of the day, weighing ratings, visual variety and similar frames."
      return {
        text:
          frame.filename +
          " · " +
          (position + 1) +
          " of " +
          saved.frames.length +
          " · " +
          (saved.edition ? saved.edition + " · " : "") +
          item.role +
          "\n" +
          origin +
          (nearby.length ? " Compare it with these nearby frames." : ""),
        target: frame.id,
        recipe,
        images: [storyPhoto(frame, item, saved, "In your story"), ...nearby],
      }
    }
    if (intent === "inspect") {
      const row = data.frames.find((f) => f.id === selected)
      if (!row) return { text: "Use + to attach the photo you want me to inspect." }
      const inspectedProof = chosen?.id === row.id ? chosen.proof : undefined
      const analysis = await api<Analysis>(
        "/studio/" +
          sid +
          "/inspect/" +
          row.id +
          (inspectedProof ? "?storyProof=" + encodeURIComponent(inspectedProof) : ""),
      )
      if (!inspectedProof && handoffQuestion(query)) {
        const color = analysis.lightroomColor === "faces"
          ? " The XMP will include the individual face adjustments you reviewed."
          : analysis.lightroomColor === "balanced"
          ? " The XMP will use the point curve and color settings you reviewed."
          : analysis.lightroomColor === "matched"
          ? " The XMP will use the refined white balance you chose in the Lightroom color check."
          : analysis.lightroomColor === "asShot"
          ? " The XMP will use the camera’s As Shot white balance."
          : analysis.lightroomColor === "inactive"
          ? " Newer settings supersede your earlier XMP color choice."
          : " Ask “Compare Lightroom color” to check the white balance."
        return { text: explainBrush(analysis.faceBrush) + color, target: row.id, images: [shot(row, rev)] }
      }
      return {
        text:
          row.filename +
          " · " +
          (inspectedProof ? "Saved story proof" : row.edited ? "Edited preview" : "Camera preview"),
        inspectedProof,
        target: row.id,
        analysis: { ...analysis, ...meterQuestion(query) },
        images: [inspectedProof && chosen && story ? storyPhoto(row, chosen, story) : shot(row, rev)],
      }
    }
    if (intent === "find") {
      const result = await findPhotos(query)
      const indexed = new Map(data.frames.map((f) => [f.id, f]))
      const images = result.matches.flatMap((f) => {
        const row = indexed.get(f.id)
        return row ? [{ ...shot(row, rev), caption: (f.review ? "Check · " : "") + f.role }] : []
      })
      return {
        text:
          (result.total
            ? asCount(result.total) +
              " matched" +
              (result.total > images.length ? " · first " + images.length : "") +
              ". Open a frame to attach it."
            : "No matches. Try a broader subject or remove a filter.") +
          (result.missing ? " " + result.missing + " unavailable." : "") +
          " Visual matches are estimates.",
        images,
        foundGroup: images.map((f) => f.id!),
      }
    }
    if (intent === "coverage") {
      if (plan.remaining) {
        const scopes = [plan.scope, ...(plan.intersect ?? [])]
        const saved = scopes.includes("story") ? await api<Story>("/studio/" + sid + "/story") : undefined
        if (saved && !saved.frames.length) return { text: "There’s no saved story to check yet." }
        const storyIds = new Set(saved?.frames.map((f) => f.id))
        const eligible = data.frames.filter(
          (f) =>
            f.pick !== -1 &&
            !f.misfire &&
            (!saved || storyIds.has(f.id)) &&
            (!scopes.includes("shortlist") || f.pick === 1) &&
            (!scopes.includes("stars") || f.rating === 5),
        )
        const remaining = eligible.filter((f) => !f.edited)
        const description =
          [
            saved && "Saved story",
            scopes.includes("shortlist") && "Shortlist",
            scopes.includes("stars") && "Five stars",
          ]
            .filter(Boolean)
            .join(" · ") || "Whole shoot"
        return {
          text:
            description +
            " · " +
            remaining.length +
            " of " +
            asCount(eligible.length) +
            " without a catalog edit. Excludes rejects and misfires." +
            (saved ? " Saved proofs are separate." : "") +
            (remaining.length > 12 ? " Showing the first 12." : ""),
          images: remaining.slice(0, 12).map((f) => shot(f, rev)),
        }
      }
      return {
        text: data.selected + " shortlisted · " + data.rejected + " rejected · " + data.edited + " edited.",
        chart: data,
      }
    }
    if (intent === "story") {
      const current = await api<Story>("/studio/" + sid + "/story")
      curate(current)
      if (!current.frames.length || /build|create|make|rebuild/i.test(query)) {
        return {
          text:
            "I can draft up to " +
            plan.count +
            " photos in capture order. " +
            (current.frames.length ? "This replaces the current story and its swap history. " : "") +
            (current.edition ? "A new draft uses catalog previews instead of saved proofs. " : "") +
            "Ratings and edits stay unchanged.",
          type: "build",
          storyVersion: current.version,
          plan,
        }
      }
      const index = new Map(data.frames.map((f) => [f.id, f]))
      const filter = query
        .match(/\b(portraits?|details?|setting|celebration|ceremony|together|moments?)\b/i)?.[0]
        .toLowerCase()
        .replace(/s$/, "")
      const photos = current.frames
        .filter((f) => !filter || f.role.toLowerCase().startsWith(filter))
        .flatMap((f) => {
          const row = index.get(f.id)
          return row ? [storyPhoto(row, f, current)] : []
        })
      return {
        text: photos.length
          ? (current.edition ? current.edition + " · " : "") +
            asCount(photos.length) +
            (filter ? " · " + filter : " in capture order") +
            ". Open any frame to look closer."
          : "I couldn’t find that category in this story.",
        images: photos,
        recipe: plan,
      }
    }
    if (["adjust", "startFrame", "point"].includes(intent)) {
      if (!selected) return { text: "Use + to choose the photo you’d like to change." }
      if (wide) {
        setMode("edit")
        attach(selected)
      }
      return enrich(data, plan, selected)
    }
    if (intent === "review" || intent === "retouch" || intent === "consistency") {
      const f = data.frames.find((f) => f.id === selected)
      return {
        text: asCount(data.total) + " in this shoot. " + data.edited + " edited.",
        images: f ? [shot(f, rev)] : [],
        link: [
          intent === "review" ? "Open editor" : "Open " + intent,
          "/shoots/" + sid + "/" + (intent === "review" ? "edit" + (f ? "/" + f.id : "") : intent),
        ],
      }
    }
    return {
      text: online ? "I couldn’t turn that into a safe edit. Which photo and what change should I preview?" :
        "I couldn’t match that to a local tool. Try “Make this photo brighter” or choose OpenAI in Assistant options.",
    }
  }
  function amendPreview(b: Bubble, updates: Partial<Bubble>) {
    write((prev) => (prev.at(-1) === b ? [...prev.slice(0, -1), { ...b, ...updates }] : prev))
  }
  async function revisePreview(b: Bubble, request: Revision, prompt?: string, compareAgainst?: number) {
    const { proof, plan, target, variations } = b
    if (!plan || !canRevise(proof, plan) || !target || locked || b !== last) return
    if (prompt) {
      compose("")
      remember(prompt)
      toggle(false)
    }
    scroll.current = true
    if (active?.id !== target) {
      amendPreview(b, { reviewError: "Return to the photo in this preview first." })
      return
    }
    const trail = variations?.trail ?? []
    const images = { ...variations?.images, [proof.take]: proof.proof }
    const current = displayedTake(proof)
    function note(message: string) {
      amendPreview(b, { reviewError: undefined, variations: { ...variations, trail, images, note: message } })
    }
    if ("explain" in request) {
      const previous = variations?.against ?? trail.at(-1)
      const old = previous ? proof.takes[previous - 1] : {}
      const now = proof.takes[proof.take - 1]
      const diff = Object.keys({ ...old, ...now }).filter(k => old[k] !== now[k])
      note((previous ? "Since version " + previous : "From the saved edit") + " · " +
        diff.map(k => preference(k, +((now[k] ?? 0) - (old[k] ?? 0)).toFixed(2), true)).join(" · ") +
        (previous ? ". Everything else stayed the same." : "."))
      return
    }
    if ("compare" in request) {
      if (request.compare && !images[request.compare]) {
        note("Open that version on this photo first so you can compare the same frame.")
        return
      }
      if (wide) setMode("edit")
      amendPreview(b, { reviewError: undefined, variations: { trail, images, against: request.compare } })
      return
    }
    if ("clarify" in request) {
      note(request.clarify)
      return
    }
    work("Rendering your preview")
    try {
      let revision = request as Revision
      if ("add" in revision) {
        const extra: Plan = await askStudio(revision.add, false)
        const moves = extra.changes || (extra.control && extra.delta ? { [extra.control]: extra.delta } : {})
        if (extra.intent !== "adjust" || (extra.scope && extra.scope !== "frame") ||
            extra.id || extra.group || extra.afterExport || extra.profileId ||
            !Object.keys(moves).length || !Object.keys(moves).every(key => info?.limits?.[key])) {
          note("Try one change to the light, color or detail in this preview.")
          return
        }
        revision = reviseValues(current, moves)
      }
      if ("clarify" in revision) {
        note(revision.clarify)
        return
      }
      if (!("take" in revision) && !("changes" in revision)) return
      if (b.reopened || plan.borrowed) await book.checkBrief(plan.borrowed?.layers)
      const result = await compare(sid, {
        action: "revise", frame: target, token: proof.token,
        ...("take" in revision ? { take: revision.take } : { changes: revision.changes }),
      })
      if (!result.takes || !result.take || !result.frames.includes(target))
        throw Error("Reopen the preview to see this change.")
      const recipe = result.takes[result.take - 1]
      const selected = result.take
      const history = "take" in revision && revision.back ? trail.slice(0, -1)
        : [...trail.slice(-31), proof.take]
      const against = compareAgainst ?? variations?.against
      const next: Bubble = {
        ...b,
        readingVersions: false,
        proof: result,
        plan: { ...plan, changes: recipe, control: undefined, delta: undefined, answer: undefined },
        text: Object.entries(result.total === 1 ? changesFor(result) : recipe)
          .map(([key, n]) => preference(key, n, level === "quiet")).join(" · ") +
          (result.total > 1 ? "\n" + scopes[plan.scope || "group"] + " · " + result.count + " of " + result.total + " ready." : ""),
        areaNote: undefined, reviewError: undefined, histogram: undefined,
        variations: {
          trail: history, images: { ...images, [selected]: result.proof },
          against: against === selected ? proof.take : against,
        },
        ...(await carryMeter(b.histogram, result.token, target)),
      }
      if (wide) setMode("edit")
      write(prev => {
        if (prev.at(-1) !== b) return prev
        if (!prompt) return [...prev.slice(0, -1), next]
        if (b.readingVersions) return [...prev.slice(0, -1), { question: prompt, text: "", target }, next]
        // Retain the conversation without replicating an entire version strip in each reply.
        const question = prev.at(-2)?.question
        const prior: Bubble = {
          text: "", earlier: question || "Previous preview", before: b.before,
          proof: b.proof, plan: b.plan, earlierAgainst: variations?.against, target,
        }
        return [...prev.slice(0, question ? -2 : -1), prior, { question: prompt, text: "", target }, next]
      })
    } catch (error) {
      amendPreview(b, { reviewError: messageFor(error) })
    } finally {
      work("")
      if (prompt) requestAnimationFrame(() => input.current?.focus({ preventScroll: true }))
    }
  }
  async function refineProfile(b: Bubble, correction: NonNullable<Bubble["refine"]>, onlyCurrent: boolean) {
    const id = b.target
    if (!id || !b.proof || !b.plan || b.plan.control !== "profile" || !b.proof.frames.includes(id)) return
    const perPhoto = { ...b.plan.perPhoto }
    const moves = { ...(onlyCurrent ? perPhoto[id] : b.plan.extras) }
    for (const [name, value] of Object.entries(correction.moves)) {
      moves[name] = +((moves[name] || 0) + value).toFixed(2)
      if (!moves[name]) delete moves[name]
    }
    if (onlyCurrent) {
      if (Object.keys(moves).length) perPhoto[id] = moves
      else delete perPhoto[id]
    }
    const plan = {
      ...b.plan,
      target: id,
      group: b.proof.frames,
      perPhoto,
      extras: onlyCurrent ? b.plan.extras : moves,
    }
    work("Checking the revised look")
    try {
      const next = await present(plan, correction.text, id)
      if (!next.proof || next.target !== id) throw Error("Check the selected photo and try a smaller change.")
      scroll.current = true
      write((prev) =>
        prev.at(-1) === b
          ? [...prev, { question: correction.text, text: "", target: id }, next]
          : prev,
      )
    } catch (e) {
      amendPreview(b, { reviewError: messageFor(e), refine: undefined })
    } finally {
      work("")
    }
  }
  function inspectArea(question: Question, fromHistogram?: Bubble) {
    // The editor already knows the exact frame while the shoot summary loads.
    // Never substitute the first catalog frame for a still-loading story.
    const frame = inspectionFrame
    if (!sid || !frame) {
      append({ text: "Attach the photo you’d like to check first." })
      return
    }
    const pending = last?.type === "apply" ? last : undefined
    if (pending && pending.target !== frame) {
      amendPreview(pending, { reviewError: "Return to the proposed photo or dismiss that preview first." })
      return
    }
    const storyProof = pending ? undefined : fromHistogram ? fromHistogram.inspectedProof : chosen?.proof
    setDetail({ ...question, frame, sid, token: pending?.proof?.token, storyProof })
  }
  function assistantSeed() {
    const proof = last?.proof
    if (
      !last ||
      !active ||
      last.target !== active.id ||
      book.temporary ||
      book.context.blocked.length ||
      book.context.missing ||
      (last.type !== "apply" && last.type !== "undo") ||
      (last.type === "undo" && proof?.token !== info?.undo?.token) ||
      !canRevise(proof, last.plan) ||
      proof.total !== 1 ||
      proof.count !== 1 ||
      (last.plan?.scope && last.plan.scope !== "frame") ||
      proof.frames[0] !== active.id ||
      proof.geometry ||
      proof.local ||
      proof.effect ||
      proof.restored ||
      last.refine
    )
      return
    return captureSeed(
      displayedTake(proof),
      [...book.context.preserve, ...(proof.preserve || [])],
      last.type === "undo" ? "applied" : "preview",
    )
  }
  function openAssistant(title = "", prompt?: string) {
    if (locked) return
    const seed = assistantSeed()
    if (!seed || !active || !last?.proof || !sid || title.length > 96) {
      const issue = book.temporary
        ? "Start a saved conversation to create a reusable assistant."
        : title.length > 96
          ? "Use a name up to 96 characters."
          : "Preview light, color or detail changes on one photo first. I can save those as an assistant."
      if (last?.returning) amendPreview(last, { returning: { ...last.returning, issue } })
      else if (last?.proof || last?.group) amendPreview(last, { reviewError: issue })
      else append({ text: issue })
      return
    }
    toggle(false)
    setCapture({
      seed,
      source: active,
      title,
      prompt,
      layers: last.plan?.borrowed?.layers,
      image: "data:image/jpeg;base64," + last.proof.proof,
    })
  }
  function closeAssistant(saved?: Entry, action?: "start" | "customize") {
    setCapture(undefined)
    if (!saved) return
    if (capture?.prompt) compose("")
    if (action === "start") startChat(withParent(saved))
    if (action === "customize") showShelf(saved)
  }
  function openLooks(request: LookRequest, prompt?: string) {
    if (locked) return
    const group = !!last?.returning || !!last?.group
    const target = group
      ? selectionFor(last!)
      : active?.edited && !active.misfire && active.pick !== -1
        ? bookmark([active.id])
        : undefined
    const issue =
      last?.type === "apply"
        ? "Apply or dismiss the current preview before trying another look."
        : request.here && (book.temporary || !turns.some(t=>t.versions))
          ? "There’s no saved comparison here. Try “Use version 2 from the Sunset chat” with the name of your chat."
        : !sid || !target
          ? group
            ? "Choose an editable set of photos before matching a look."
            : "Open an edited photo or a saved selection to try another look."
          : targetIssue(request, group) ||
            (target.part !== "all" && request.part !== "all" && target.part !== request.part
              ? "This set protects those settings. Start a new review to change them."
              : "")
    if (issue || !target) {
      if (last?.returning) amendPreview(last, { returning: { ...last.returning, issue } })
      else if (last?.type === "apply" || last?.group) amendPreview(last, { reviewError: issue })
      else append({ text: issue })
      return
    }
    if (last?.group && last.reviewError) amendPreview(last, { reviewError: undefined })
    toggle(false)
    pickLook({ target, group, request, prompt })
  }
  async function previewBorrowed(draft: LookDraft) {
    if (!borrowing || !sid || busy) return
    const { target, group } = borrowing
    if (!group && target.ids[0] !== active?.id) throw Error("Return to the photo you chose.")
    if (group && (!last || JSON.stringify(target) !== JSON.stringify(selectionFor(last))))
      throw Error("The selection changed. Reopen saved looks.")
    const data = await load()
    const { plan, ids, label, proofVersions } = await borrowPlan(book, sid, data.frames, borrowing, draft)
    const answer = await enrich(data, plan, plan.target, proofVersions)
    const allowed = new Set(ids)
    if (answer.type !== "apply" || !answer.proof) throw Error(answer.text || "Try a different look.")
    if (!answer.proof.frames.length || answer.proof.frames.some((id) => !allowed.has(id)))
      throw Error("Check the selected photos again.")
    if (draft.comparison && (answer.target !== draft.comparison.sample ||
        answer.proof.proof !== draft.comparison.proof ||
        !answer.proof.frames.includes(draft.comparison.sample)))
      throw Error("The photo changed. Refresh and compare again before continuing.")
    await book.checkBrief(plan.borrowed!.layers)
    if (draft.byPhoto && (!answer.proof.proofVersions || !answer.proof.samples?.length))
      throw Error("Choose at least two eligible photos and two available versions.")
    pickLook(undefined)
    setReference(undefined)
    if (wide) setMode("edit")
    attach(answer.target || ids[0])
    scroll.current = true
    if (borrowing.prompt) compose("")
    const title =
      label + (draft.part === "all" ? "" : draft.part === "light" ? " · Light only" : " · Color only")
    append({ question: borrowing.prompt || title, text: "", target: answer.target })
    append({ ...answer, text: borrowing.prompt ? title + "\n" + answer.text : answer.text })
    if (draft.byPhoto) checkSet({ sid, proof: answer.proof })
  }

  async function openSelection(saved: SavedPhotos, query = "Review my saved selection") {
    if (locked || !sid) return
    compose("")
    toggle(false)
    scroll.current = true
    work("Checking current edits")
    try {
      const data = await load()
      const returning = resumePhotos(saved, data.frames)
      const ready = returning.scene.eligible
      append({ question: query, text: "" })
      if (!ready.length) {
        append({
          text: "None of these saved photos are available to edit. Check for missing, rejected or unedited photos in this shoot.",
          savedLink: saved,
        })
        return
      }
      if (wide) setMode("edit")
      attach(ready[0])
      append({
        text: returning.unavailable
          ? ready.length + " of " + saved.count + " available. Missing, rejected or unedited photos stay out."
          : "Review the current edits before continuing.",
        returning,
        target: ready[0],
      })
    } catch (e) {
      append({ text: messageFor(e), savedLink: saved })
    } finally {
      work("")
    }
  }
  async function previewSelection(b: Bubble) {
    const state = b.returning
    if (locked || b !== last || !state?.choice || state.issue) return
    work("Checking saved photos")
    const fail = (issue: string) => amendPreview(b, { returning: { ...state, issue } })
    try {
      const preview = state.choice
      const [data] = await Promise.all([load(), book.checkBrief()])
      const group = exactSet(state, data.frames)
      let source: Plan
      if (preview.kind === "brief") source = await lookPlan(book, sid, group[0], preview.index, true)
      else if (preview.kind === "photo") {
        const reference =
          "image" in preview
            ? { image: preview.image }
            : "referenceFrame" in preview
              ? { referenceFrame: preview.referenceFrame }
              : { referenceId: preview.referenceId }
        source = {
          intent: "adjust",
          control: "reference",
          strength: 70,
          extras: book.context.changes,
          ...reference,
        }
      } else source = { intent: "adjust", changes: preview.changes }
      if (
        source.referenceFrame &&
        !data.frames.some((f) => f.id === source.referenceFrame && f.edited && !f.misfire && f.pick !== -1)
      )
        throw Error("This reference is unavailable. Choose another photo.")
      if (source.referenceFrame !== state.exclude)
        throw Error("The example changed. Choose it again to continue.")
      const held = restrictions(state.original, book.context.preserve, preview)
      if (source.changes && Object.keys(source.changes).every((k) => held.includes(k))) {
        fail("Those controls are protected. Choose a different adjustment.")
        return
      }
      const plan: Plan = {
        ...source,
        scope: "group",
        group,
        target: group[0],
        preserve: held,
        matchPart: state.original.part,
      }
      const query =
        preview.kind === "adjust"
          ? preview.label
          : preview.kind === "photo"
            ? "Match this reference"
            : preview.index < 0
              ? "Preview my current look"
              : "Match example " + (preview.index + 1)
      work("Preparing a fresh preview")
      const answer = await present(plan, query, group[0])
      if (!answer.proof || answer.type !== "apply") {
        fail(answer.text || "Reopen the selection and try again.")
        return
      }
      const expected = new Set(group)
      if (answer.proof.frames.some((id) => !expected.has(id))) {
        fail("The preview scope changed. Review your selection again.")
        return
      }
      scroll.current = true
      write((prev) =>
        prev.at(-1) !== b
          ? prev
          : [
              ...prev.slice(0, -1),
              {
                ...b,
                returning: {
                  ...state,
                  original: { ...state.original, held },
                  scene: { ...state.scene, picked: group },
                },
              },
              { question: query + " · " + asCount(group.length), text: "", target: group[0] },
              answer,
            ],
      )
    } catch (e) {
      fail(messageFor(e))
    } finally {
      work("")
    }
  }
  // A pending job can change the active photo, preview or chat. A Return
  // pressed during that job is never queued against the next context.
  function submitDraft(value: string) {
    if (!value.trim()) return
    showUnsent(locked)
    if (!locked) void send(value)
  }
  async function reopenDraft(row: Entry, turns?: Turn[]) {
    if (!row.draft || row.archived || !sid || book.temporary) throw Error("Open a saved chat in this shoot.")
    await load()
    const proof = await post<Proof>(sid + "/adjust", { action: "resumeReview", chat: row.id, rev: row.draft.rev })
    if (!proof.resume || !proof.frames.includes(proof.resume.position)) throw Error("Check the saved review again.")
    if (turns) startChat(row, turns, false, proof.resume.position)
    checkSet({sid, proof, chat:row.id})
  }
  async function savedReview(clear = false, question?: string) {
    if (locked || !sid || !book.review || book.temporary) return
    if (last?.type === "apply" && !clear) {
      amendPreview(last, { reviewError: "Apply or dismiss this preview before resuming the saved review." })
      return
    }
    if (question) compose("")
    const chat = book.current.id
    const ref = { chat, rev: book.review.rev }
    toggle(false)
    work(clear ? "Clearing the saved review" : "Checking photos and instructions")
    try {
      if (clear) {
        await post(sid + "/adjust", { action: "clearReview", ...ref })
        book.markReview()
        return
      }
      await book.checkBrief()
      await reopenDraft({...book.current, draft:book.review})
      if (question) append({question, text:""})
    } catch (e) {
      branchIssue(messageFor(e))
      void book.load().catch(() => {})
    } finally { work("") }
  }

  async function reopenBrush(request: BrushReview) {
    if (!sid || locked || last?.brushReview !== request) return
    work("Checking photos and instructions")
    try {
      await book.checkBrief()
      if (book.context.preserve.includes("Exposure2012") || refPhoto)
        throw Error("Check your protected settings and references before previewing brushes.")
      branchIssue("")
      setLighting({ sid, ...request, faces: request.faces ?? "shade", faceOnly: true, set: true })
    } catch (e) {
      branchIssue(messageFor(e))
    } finally {
      work("")
    }
  }
  function lightFollowup(query: string) {
    return /^(?:please )?(?:(?:try |make (?:it|that) |use )?(?:half |50% strength)|(?:just|only) (?:the )?(?:\w+ )?(?:darkest|brightest)\b)/i.test(
      query,
    )
  }
  async function checkLight(query: string, brush = false) {
    const previous = last?.lightReview
    const group = last?.group || last?.returning || last?.foundGroup || previous || last?.brushReview?.group
    const refine = !brush && previous && lightFollowup(query)
    function issue(text: string) {
      if (last?.returning) amendPreview(last, { returning: { ...last.returning, issue: text } })
      else if (last?.group || last?.type === "apply") amendPreview(last, { reviewError: text })
      else if (group || (last?.type && !["undo", "done", "retry"].includes(last.type))) branchIssue(text)
      else append({ text })
    }
    toggle(false)
    compose("")
    branchIssue("")
    if (!sid || !info) return issue("Open a shoot to check the light in your edited photos.")
    if (refPhoto || (last?.type && !["done", "retry", "undo"].includes(last.type) && !last.group))
      return issue("Finish or dismiss the current proposal or reference before checking the light.")
    scroll.current = true
    work("Checking your request")
    try {
      function show(result: Proof & ToneResult) {
        append({ question: query, text: "" })
        const lightReview = result.count ? result : undefined
        append({ text: toneSummary(result, refine ? query : undefined), lightReview })
        if (lightReview) checkSet({ sid: sid!, proof: lightReview, chat: book.current.id })
      }
      if (previous && refine) {
        await book.checkBrief()
        return show(
          await post<Proof & ToneResult>(sid + "/tone/refine", { token: previous.token, prompt: query }),
        )
      }
      const plan: Plan = await askStudio(query, false)
      if (plan.intent !== (brush ? "faceBrushSet" : "tone"))
        return issue(
          (plan.intent === "help" && plan.answer) ||
            (brush ? "Try “Lift only the faces in my shortlist.”" : "Try “Brighten the dark photos in my shortlist.”"),
        )
      const narrowed = plan.scope === "group" || (plan.scope === "context" && !!group)
      const selected =
        narrowed && last
          ? last.brushReview?.group
            ? bookmark(last.brushReview.group, "all", last.plan?.preserve)
            : previous
            ? bookmark(previous.frames, "all", previous.preserve)
            : last.foundGroup
              ? bookmark(last.foundGroup)
              : last.group && last.plan?.sourceScope
                ? bookmark(
                    (
                      last.scene?.picked ??
                      last.manual ??
                      (last.plan.manualGroup ? [] : (last.plan.group ?? []))
                    ).filter((id) => id !== last.plan?.referenceFrame && id !== last.plan?.exclude),
                    last.plan.matchPart,
                    last.plan.preserve,
                  )
                : selectionFor(last)
          : undefined
      if (narrowed && !selected) return issue("Choose the photos to check first, or ask for the whole shoot.")
      if ((last?.group || last?.returning) && !narrowed)
        return issue("Finish this selection first, or ask for the darker photos in this selection.")
      const preserve = protection([...book.context.preserve, ...(selected?.held ?? [])], selected?.part)
      await book.checkBrief()
      if (brush) {
        const scope = plan.scope === "context" ? (selected ? "group" : "edited") : plan.scope
        const origin = previous?.tone?.scope
        const source = selected
          ? (origin === "stars" || origin === "shortlist" || origin === "story"
              ? origin : previous?.tone?.sourceScope ?? last?.plan?.sourceScope ?? undefined)
          : undefined
        if (!brushScope(scope) || (source !== undefined && source !== "shortlist" && source !== "stars"))
          return issue("Choose catalog edits for face brushes. Saved story previews stay read-only.")
        if (preserve.includes("Exposure2012"))
          return issue("Exposure is protected in this selection or chat. No face brushes were added.")
        if (selected && selected.ids.length > 60)
          return issue("Choose up to 60 photos for a selection, or ask me to check an entire shoot.")
        const label = scope === "group" ? asCount(selected!.ids.length) + " selected" : lightingScopes[scope]
        const soften = softerFaceRequest(query) === "set"
        if (soften !== (plan.care === "faceDim") || (!soften && plan.care !== undefined))
          return issue("Choose whether to brighten or tone down faces first.")
        const brushReview: BrushReview = {
          scope, sourceScope: source, group: selected?.ids, faces: soften ? "bright" : "shade",
        }
        append({ question: query, text: "" })
        append({
          text: label + (soften
            ? " · Check bright highlights on one face per photo. Choose the person in group shots."
            : " · You can lift one shadowed face per photo. Choose the person in group shots."),
          brushReview,
          plan: { intent: "faceBrushSet", sourceScope: source, preserve },
        })
        setLighting({ sid, ...brushReview, faceOnly: true, set: true })
        return
      }
      work("Measuring light in your edits")
      const result = await searchLocally(
        sid + "/tone",
        {
          prompt: query,
          preserve,
          ...(selected
            ? {
                group: selected.ids,
                sourceScope: previous?.tone?.sourceScope ?? last?.plan?.sourceScope,
                storyVersion: previous?.tone?.storyVersion ?? last?.plan?.storyVersion,
              }
            : {}),
        },
        async (id) => {
          await book.checkBrief()
          return post<Proof & ToneResult>(sid + "/tone/" + id, {})
        },
      )
      show(result)
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError")) issue(messageFor(e))
    } finally {
      work("")
    }
  }
  async function checkCull(question:string,focus:AuditTopic,proposal?:Plan) {
    compose("")
    toggle(false)
    branchIssue("")
    if (!sid) return branchIssue("Open a shoot to check the cull.")
    if (refPhoto || last?.group || last?.returning || last?.lightReview ||
        (last?.type && !["undo","done","retry"].includes(last.type)))
      return branchIssue("Finish or dismiss the current proposal first.")
    if (!proposal && (last?.foundGroup || pin) && !/\b(?:this shoot|whole shoot|my cull|my flags)\b/i.test(question))
      return branchIssue("This checks all flags in the shoot. Ask “Check my cull” to continue.")
    work("Checking the flags and gaps")
    try {
      await book.checkBrief()
      const audit=await api<CullAudit>("/studio/"+sid+"/cull-audit")
      const chosen=proposal?.additions
      const ids=new Set(audit.items.map(o=>o.id))
      if(proposal && (audit.revision!==proposal.cullRevision||!chosen?.length||
         new Set(chosen).size!==chosen.length||chosen.some(id=>!ids.has(id))))
        throw Error("The cull changed. Ask your agent to check again.")
      const request:AuditRequest={...audit,sid,chat:book.current.id,focus,chosen}
      if(proposal?.exchangeApproval && chosen) {
        const plan=await previewFlags(request,info?.frames??[],chosen,true)
        if(plan.approval!==proposal.exchangeApproval)throw Error("The flags changed. Ask your agent to check again.")
        request.preview={proposal:plan,page:0,topic:"all"}
      }
      if (wide && !draft) setMode("cull")
      scroll.current=true
      append({question,text:""})
      append({text:chosen?"Review these photos before changing flags.":auditReport(audit.summary).split("\n")[0],
        shortlistReceipt:last?.shortlistReceipt,cullAudit:request})
    } catch(e) {
      branchIssue(messageFor(e))
    } finally {
      work("")
    }
  }

  async function rebuildFlags(request:AuditRequest,ids:string[]){
    if(locked||last?.cullAudit!==request||request.sid!==sid||request.chat!==book.current.id)
      throw Error("Reopen the cull for this shoot first.")
    work("Checking your selection")
    try {
      const proposal=await api<FlagProposal>("/studio/"+sid+"/cull-audit",{
        method:"POST",body:JSON.stringify({action:"preview",revision:request.revision,ids}),
      })
      if(proposal.before!==request.summary.flagged||proposal.ids.length!==ids.length||
         proposal.ids.some((id,i)=>id!==ids[i]))throw Error("Check the cull again before rebuilding.")
      await openShortlist({sid,chat:request.chat,question:"Rebuild at "+proposal.before+" including "+asCount(ids.length),
        options:{count:proposal.before,exact:true,avoidBlinks:false,mustKeep:{source:"photos",photos:ids}}},true)
    }finally{
      work("")
    }
  }

  async function addFlags(request:AuditRequest,proposal:FlagProposal) {
    if (locked || last?.cullAudit!==request || request.sid!==sid || request.chat!==book.current.id)
      throw Error("Reopen the cull for this shoot first.")
    work(proposal.leaving?"Switching flags":"Adding flags")
    try {
      await book.checkBrief()
      const result=await api<FlagProposal>("/studio/"+sid+"/cull-audit",{
        method:"POST",body:JSON.stringify({action:proposal.leaving?"applyExchange":"apply",revision:request.revision,
          ids:proposal.ids,approval:proposal.approval,leaving:proposal.leaving,preserve:proposal.preserve}),
      })
      if(!result.undo||result.approval!==proposal.approval||result.after!==proposal.after)
        throw Error("Check the saved flags before trying again.")
      refreshFlags()
      scroll.current=true
      append({question:(proposal.leaving?"Swap in ":"Add flags to ")+asCount(result.ids.length),text:""})
      append({type:"done",text:(proposal.leaving?"Swapped in ":"Added ")+asCount(result.ids.length)+". "+result.after+" flagged in all. Other decisions stayed the same.",
        shortlistReceipt:{token:result.undo,sample:result.ids.slice(0,4),incoming:true}})
      await load().catch(()=>branchIssue("Flags saved. Refresh to see the current shortlist."))
    } finally {
      work("")
    }
  }

  async function openShortlist(request: ShortlistDraft, afterCull = false) {
    const [{frames,shortlist_target:guide}] = await Promise.all([
      api<{frames: ReviewPhoto[];shortlist_target?:TargetGuide}>("/shoots/" + sid + "/frames?review=true"), book.checkBrief(),
    ])
    if (wide && !draft) setMode("cull")
    if (frames.some(f => f.cull_score != null)) {
      setDeliverySet({...request, frames,guide})
      return
    }
    if (afterCull) throw Error("No photos have scores yet. Check the cull before trying again.")
    const proposal = await present({intent:"cull", scope:"shoot"}, request.question)
    append({question:request.question, text:""})
    append({...proposal, afterCull:request,
      text:"First, score this shoot. You’ll review the shortlist separately. " + proposal.text})
  }

  async function previewShortlist(query: string) {
    toggle(false)
    compose("")
    branchIssue("")
    if (!sid) return branchIssue("Open a shoot to preview a shortlist.")
    if (refPhoto || last?.group || last?.returning || last?.lightReview ||
        (last?.type && !["undo","done","retry"].includes(last.type)))
      return branchIssue("Finish or dismiss the current proposal or reference before choosing a shortlist.")
    if (last?.foundGroup && !/\b(?:shoot|whole wedding|entire wedding)\b/i.test(query))
      return branchIssue("This would cover the whole shoot. Try “Shortlist 100 photos from this shoot.”")
    work("Checking the shortlist")
    try {
      const options = await askStudio(query, false)
      if (options.intent!=="shortlistPreview" || options.scope!=="shoot" || !Number.isSafeInteger(options.count) ||
          (options.suggested===true ? options.count!==0 : options.count<1) || [options.percent,options.exact,options.spread,options.avoidBlinks].some(x=>typeof x!=="boolean"))
        return branchIssue(options.answer || "Try “Shortlist 100 photos across the day” for the whole shoot.")
      await openShortlist({sid,chat:book.current.id,question:query,options})
    } catch(e) {
      branchIssue(messageFor(e))
    } finally {
      work("")
    }
  }

  function shortlistApplied(result: ShortlistResult) {
    if (!shortlist) return
    setDeliverySet(undefined)
    scroll.current = true
    append({question:shortlist.question,text:""})
    const time = result.timeline
    const coverage = time && time.periods>1
      ? " Across " + time.covered + " of " + time.periods + " photographed 10-minute periods." : ""
    const ids = new Set(result.selected_ids)
    const ordered = shortlist.frames.filter(f=>ids.has(f.id))
    const sample = Array.from({length: Math.min(4,ordered.length)},(_,i) =>
      ordered[Math.round(i*(ordered.length-1)/Math.max(1,Math.min(4,ordered.length)-1))].id)
    append({
      type:"done",
      text: (result.undo ? "Flagged " : "Already flagged ") + asCount(result.selected) + "." + coverage +
        " Ratings and edits stayed the same.",
      shortlistReceipt: result.undo ? {token:result.undo,sample} : undefined,
    })
    refreshFlags()
    void load().catch(()=>branchIssue("Shortlist saved. Refresh to see the current flags."))
  }

  async function restoreShortlist(query: string) {
    compose("")
    branchIssue("")
    const receipt = last?.shortlistReceipt
    if (!receipt || !sid)
      return branchIssue("Open Shortlist in the Choose workspace to review the latest saved shortlist and undo it.")
    work("Restoring flags")
    try {
      await book.checkBrief()
      const result=await api<{restored:number;skipped:number}>("/shoots/"+sid+"/shortlist/undo",{
        method:"POST",body:JSON.stringify({token:receipt.token}),
      })
      refreshFlags()
      append({question:query,text:""})
      append({type:"done",text:"Restored flags on "+asCount(result.restored)+"."+
        (result.skipped ? " Kept newer decisions on "+asCount(result.skipped)+"." : "")})
      await load().catch(()=>branchIssue("Shortlist restored. Refresh to see the updated flags."))
    } catch(e) {
      branchIssue(messageFor(e))
    } finally {
      work("")
    }
  }
  async function previewGentler(query: string, request: BrushRequest | string) {
    toggle(false)
    compose("")
    branchIssue("")
    if (typeof request === "string") return branchIssue(request)
    const undo = info?.undo
    const ids = undo?.brushFrames
    if (!sid || !undo || !ids?.length || ids.length !== undo.count || new Set(ids).size !== ids.length ||
        (last?.brushed && last.lightReceipt?.token !== undo.token))
      return branchIssue("I can only soften the latest face brush. Check your edit history before continuing.")
    if (refPhoto || last?.group || last?.returning || last?.lightReview ||
        (last?.type && !["undo", "done", "retry"].includes(last.type)))
      return branchIssue("Finish or dismiss the open review or reference first.")
    if (book.context.preserve.includes("Exposure2012"))
      return branchIssue("Your chat protects exposure. Leave that protection off to adjust a face brush.")
    if (request.current && (!active || !ids.includes(active.id) || (wide && mode === "story" && !chosen)))
      return branchIssue("This photo wasn’t in the last face edit. Open a photo from that edit first.")
    if (!request.current && ((last?.brushed && last.brushAnchor !== active?.id) ||
        (ids.length > 1 && /\b(?:his|her|that person|one person)\b/i.test(query))))
      return branchIssue("Open the photo you want and ask for “Less face light on this photo.”")
    work("Checking the last face edit")
    try {
      await book.checkBrief()
      setBrushPlan({
        sid, chat: book.current.id, question: query, token: undo.token,
        ids: request.current && active ? [active.id] : ids, amount: request.amount,
      })
    } catch (e) {
      branchIssue(messageFor(e))
    } finally {
      work("")
    }
  }
  async function reviewAdditions(query: string, request: NonNullable<ReturnType<typeof incomingRequest>>) {
    if (!sid || refPhoto || last?.group || last?.returning || last?.lightReview || last?.cullAudit ||
        last?.foundGroup || (last?.type && !["undo", "done", "retry"].includes(last.type)))
      return branchIssue("Open the shoot and finish the current review before checking additions.")
    if (request.type === "clarify")
      return branchIssue("Which photos? Try “Show my latest additions” or “Make my latest additions warmer”.")
    const receipt = last?.shortlistReceipt
    branchIssue("")
    work("Checking additions")
    try {
      const [selection, data] = await Promise.all([
        post<Incoming>(sid + "/shortlist-additions", receipt ? { token: receipt.token } : {}),
        load(),
        book.checkBrief(),
      ])
      if (last?.additions && last.additions.sourceScope !== selection.sourceScope)
        throw Error("Those flags changed. Reopen the shortlist to check the latest additions.")
      const members = addedPhotos(selection, data.frames)
      const title = asCount(members.length) + " added to the shortlist."
      let answer: Bubble
      if (request.type === "inspect") {
        answer = { text: title, additions: selection, images: members.map(f => shot(f, rev)) }
      } else {
        const plan = incomingPlan(selection, data.frames, request, book.context.preserve, query)
        if (book.context.missing || book.context.blocked.length)
          throw Error("Review your chat instructions before changing these photos.")
        const preview = await present(plan, query, plan.target)
        const expected = new Set(selection.ids)
        const ids = preview.proof?.frames ?? preview.batch?.ids
        if (preview.batch && preview.batch.eligible + preview.batch.edited !== expected.size)
          throw Error("Some additions are protected. Review the photos before creating first edits.")
        if (!ids || ids.some(id => !expected.has(id)))
          throw Error("Check the additions again before editing.")
        answer = { ...preview, text: title + " " + preview.text }
      }
      compose("")
      scroll.current = true
      append({ question: query, text: "" })
      append(answer)
    } catch (error) {
      branchIssue(messageFor(error))
    } finally {
      work("")
    }
  }

  async function checkProposal(b:Bubble) {
    if (locked || b!==last || !online || !b.before || !b.proof || !b.target) return
    const context = contextKey.current
    work("Comparing the two previews")
    try {
      const images = await Promise.all([assistantImage(b.before.url),assistantImage("data:image/jpeg;base64,"+b.proof.proof)])
      if (context !== contextKey.current) return
      const check = await directStudio({prompt:b.plan?.query || b.plan?.answer || "Check this proposed change for visible problems.",images,review:true})
      if (context === contextKey.current) amendPreview(b,{check:{token:b.proof.token,text:check.answer}})
    } catch(e) {amendPreview(b,{reviewError:messageFor(e)})}
    finally {work("")}
  }
  async function runDesktopTool(b:Bubble) {
    if (locked || b!==last || !b.toolCall || sid!==b.toolCall.shoot || b.toolCall.frame!==active?.id) return
    work("Checking this shoot")
    try {
      const {_images, ...result} = await post<{_images?:string[];[key:string]:unknown}>("desktop-tools",{...b.toolCall,confirm:true})
      amendPreview(b,{toolCall:undefined,text:toolSummary(b.toolCall.name,result),toolResult:JSON.stringify(result,null,2),
        images:_images?.map((data,i)=>({name:"Preview "+(i+1),url:"data:image/jpeg;base64,"+data}))})
    } catch(e) {amendPreview(b,{toolCall:undefined,text:messageFor(e)})}
    finally {work("")}
  }
  async function send(text: string, known?: Plan) {
    const query = text.trim()
    if (!query || locked || connecting) return
    const useVision = vision && !known
    if (!known) see(undefined)
    if (!known && /^\/?mcp[: ]+\S/i.test(query)) {
      if (last?.type && !["done","undo","retry"].includes(last.type)) {
        amendPreview(last,{reviewError:"Finish or dismiss the current proposal first."})
        return
      }
      compose("")
      toggle(false)
      append({question:query,text:"",target:active?.id})
      if (!online) {
        append({text:"Choose OpenAI in Assistant options to plan an MCP request."})
        return
      }
      const context = contextKey.current
      work("Checking tool access")
      try {
        const session = await api<{active:boolean;generation:string;shoot:string}>("/studio/desktop-tools")
        if (context!==contextKey.current) return
        if (!sid || !session.active || session.shoot!==sid) {
          append({text:"Connect this shoot under External agents, then ask again.",recipe:{intent:"agents"}})
          return
        }
        work("Choosing a Studio tool")
        const result = await directStudio({prompt:query,history:recentRequests(turns),tools:true})
        if (context!==contextKey.current) return
        if (result.intent==="tool") {
          append({text:result.name.replaceAll("_"," ").replace(/^./,(v:string)=>v.toUpperCase()),toolCall:{name:result.name,arguments:result.args,shoot:sid,generation:session.generation,frame:active?.id}})
        } else append({text:result.answer})
      } catch(e) {
        if (context===contextKey.current) append({text:messageFor(e)})
      } finally {work("")}
      return
    }
    if (!known) {
      const receipt = last?.shortlistReceipt
      const context = last?.additions || receipt?.incoming ? "incoming" : receipt ? "shortlist" : undefined
      const request = incomingRequest(query, context)
      if (request) return reviewAdditions(query, request)
    }
    const card=auditView.current
    const activeAudit=last?.cullAudit
    if(!known && card && activeAudit && info && sid===activeAudit.sid && activeAudit.chat===book.current.id) {
      if(card.reviewing && /^(?:please )?(?:keep (?:the )?(?:middle (?:one|photo|shot)|photo in the middle)|(?:don’t|don't|do not) (?:lose|remove|drop) (?:the )?middle (?:one|photo|shot))[.!?]*$/i.test(query)){
        if(!card.revise || card.busy || refPhoto || pin)return branchIssue("Open a single swap without attachments to keep the middle photo.")
        branchIssue("")
        compose("")
        scroll.current=true
        const preview=await card.revise()
        if(preview)write(prev=>prev.at(-1)!==last?prev:prev.concat(
          {question:query,text:""},
          {text:"That one stays. Here’s another option.",cullAudit:{...activeAudit,preview},shortlistReceipt:last.shortlistReceipt}))
        return
      }
      const follow=auditFollowup(query,card.page,activeAudit.summary.flagged)
      if(follow) {
        if(card.busy||card.reviewing||activeAudit.chosen||refPhoto||pin)
          return branchIssue("Return to the suggestions and clear attachments before choosing photos by number.")
        if("error" in follow)return branchIssue(follow.error)
        branchIssue("")
        work("Checking the exact flags")
        try {
          await book.checkBrief()
          const proposal=await previewFlags(activeAudit, info.frames, follow.ids, follow.exchange)
          if(auditView.current===null)return
          const preview={proposal,topic:card.topic,page:Math.floor((card.page.start-1)/6)}
          compose("")
          scroll.current=true
          write(prev=>prev.at(-1)!==last?prev:prev.concat(
            {question:query,text:""},
            {text:proposal.leaving?"Here’s how I’d make room.":"Here’s what I’d add.",
             cullAudit:{...activeAudit,preview},shortlistReceipt:last.shortlistReceipt}))
        } catch(e) {
          branchIssue(messageFor(e))
        } finally {work("")}
        return
      }
    }
    const audit=!known&&auditQuestion(query,mode==="cull"||!!last?.cullAudit||!!last?.shortlistReceipt)
    if(audit)return checkCull(query,audit)
    if (!known && cullStatusQuestion(query)) {
      if (refPhoto || last?.group || last?.returning || last?.lightReview ||
          (last?.type && !["undo","done","retry"].includes(last.type)))
        return branchIssue("Finish the current proposal first. Your review is still here.")
      known = { intent: "cullStatus" }
    }
    if (!known && shortlistUndo(query, !!last?.shortlistReceipt)) return restoreShortlist(query)
    if (!known && timeCheckQuestion(query)) {
      compose("")
      toggle(false)
      branchIssue("")
      if (!sid) return branchIssue("Open a shoot to check capture times.")
      if (refPhoto || last?.group || last?.returning || last?.lightReview ||
          (last?.type && !["undo","done","retry"].includes(last.type)))
        return branchIssue("Finish or dismiss the current proposal before checking camera times.")
      if ((last?.foundGroup || pin) && !/\b(?:this|the whole) shoot\b/i.test(query))
        return branchIssue("Time checks use the entire shoot. Ask “Check capture times for this shoot.”")
      setTimeRequest({sid,chat:book.current.id})
      return
    }
    const named = !known ? namedBurst(query) : undefined
    const compareScope = named ? "named" : !known && alternativesQuestion(query)
    if (compareScope) {
      compose("")
      toggle(false)
      branchIssue("")
      if (!sid) return branchIssue("Open a shoot to compare flagged photos.")
      if (refPhoto || last?.group || last?.returning || last?.lightReview ||
          (last?.type && !["undo","done","retry"].includes(last.type)))
        return branchIssue("Finish or dismiss the current proposal before comparing flags.")
      if (named === "clarify")
        return branchIssue("Give me two filenames from the same burst. Try “Keep both DSC0005 and DSC0006” or “Replace DSC0005 with DSC0006.”")
      if (compareScope === "clarify" || (compareScope !== "photo" && last?.foundGroup && !/shortlist|flagged photos/i.test(query)))
        return branchIssue("Try “Compare alternatives for this photo” or “Check my shortlist for better expressions.”")
      const target = named ? pin : compareScope === "photo" ? pin ?? frameId : undefined
      if (compareScope === "photo" && !target) return branchIssue("Attach one flagged photo to compare its burst.")
      if (wide && !draft) setMode("cull")
      setCompareRequest({sid,chat:book.current.id,question:query,target,named,focusSet:compareScope==="eyes"||compareScope==="long"||compareScope==="groups"?compareScope:undefined})
      return
    }
    if (!known && shortlistQuestion(query)) return previewShortlist(query)
    const soften = !known && softerFaceRequest(query)
    if (soften === "clarify") {
      compose("")
      return branchIssue("Try “Make her face a little less bright” on one photo, or “Tone down bright faces in these photos.”")
    }
    if (soften === "set" && !last?.gallery) return checkLight(query, true)
    const follow = !known && !soften && brushFollowup(query, !!last?.brushed)
    if (follow) return previewGentler(query, (last?.softened && brushDirectionIssue(query)) || follow)
    if (!known && faceBrushRequest(query)) return checkLight(query, true)
    if (!known && !soften && (lightCondition(query) || (last?.lightReview && lightFollowup(query))) &&
        !faceLightQuestion(query) && !faceFillQuestion(query) && !unresolvedLightSet(query))
      return checkLight(query)
    if (!known && resumeQuestion(query)) {
      if (book.review) await savedReview(false, query)
      else if (book.temporary || (last?.type && !["undo","retry","done"].includes(last.type))) {
        compose("")
        const text = book.temporary ? "Temporary chats don’t save reviews." :
          "Finish or dismiss the current proposal before opening another review."
        if (last?.type === "apply") amendPreview(last, {reviewError:text})
        else branchIssue(text)
      } else {
        compose("")
        toggle(false)
        showShelf("reviews")
      }
      return
    }
    if (!known && individualQuestion(query)) {
      const tip = "Preview two versions on a group first. Then you can choose one for each photo."
      if (last?.type === "apply" && sid && info && last.proof?.proofVersions && !last.refine) {
        toggle(false)
        checkSet({ sid, proof: last.proof })
      } else if (last?.type && !["done", "undo", "retry"].includes(last.type))
        amendPreview(last, { reviewError: tip })
      else append({ text: tip })
      compose("")
      return
    }
    const versions = !known && comparisonRequest(query)
    if (
      versions &&
      last?.type === "apply" &&
      canRevise(last.proof, last.plan) &&
      (versions.take == null) === (versions.against == null)
    ) {
      const pair = chooseComparison(last.proof, versions)
      if (typeof pair === "string") amendPreview(last, { reviewError: pair })
      else if (!last.variations?.images[pair.against] && pair.against !== last.proof.take)
        amendPreview(last, { reviewError: "Open the version on this photo first so both sides match." })
      else if (pair.take === last.proof.take) await revisePreview(last, { compare: pair.against }, query)
      else await revisePreview(last, { take: pair.take }, query, pair.against)
      return
    }
    if (versions && past.some((t) => t.versions) && last?.type !== "apply") {
      const source = latestVersions(past, active?.id)
      if (source) await reopenVersions(source.turn, source.through, versions, query)
      else branchIssue("Choose the photo you were comparing or use Compare versions in its earlier reply.")
      return
    }
    const fromEdit = !known && assistantRequest(query)
    if (fromEdit) {
      openAssistant(fromEdit.title, query)
      return
    }
    const borrowingRequest = !known && borrowRequest(query)
    if (borrowingRequest) {
      openLooks(borrowingRequest, query)
      return
    }
    if (!known && resumeQuery(query)) {
      const saved = lastBookmark(turns)
      compose("")
      if (saved) await openSelection(saved, query)
      else append({ text: "There’s no saved selection here yet. Choose a set of photos to edit first." })
      return
    }
    if (
      !known &&
      last?.returning &&
      info &&
      !/^(?:(?:start (?:a )?)?new (?:chat|conversation)|(?:show|open)(?: my)? (?:chats|conversations|chat history))[.!?]?$/i.test(
        query,
      )
    ) {
      const current = last.returning
      compose("")
      toggle(false)
      scroll.current = true
      if (/^(cancel|dismiss|back to chat|close selection)[.!]?$/i.test(query)) {
        append({ text: "Selection closed. No edits applied." })
        return
      }
      if (
        /^(preview|preview (?:it|these|the changes|the selection))[.!]?$/i.test(query) &&
        current.choice &&
        !current.issue
      ) {
        await previewSelection(last)
        return
      }
      const choice = savedChoice(query)
      const next =
        /^(?:(?:only |just )?(?:photos )?(?:after|before|from|between) |(?:undo (?:last )?selection|clear selection|show chosen photos|show matches)[.!?]?$)/i.test(
          query,
        )
          ? sceneCommand(current.scene, query, info.frames)
          : undefined
      const draft: Returning = choice
        ? chooseStyle(current, choice, book.context.examples)
        : next
          ? { ...current, scene: next, issue: undefined }
          : {
              ...current,
              issue: "Nothing changed. Try “make these brighter”, “use example 1” or “back to chat”.",
            }
      if (
        choice?.kind === "brief" &&
        (choice.index >= book.context.examples.length ||
          (choice.index === -1 &&
            !book.context.profile &&
            (/\bprofile\b/i.test(query) || !Object.keys(book.context.changes).length)))
      ) {
        draft.issue = "Choose an available example or set a look in Chat settings."
        draft.choice = undefined
        draft.exclude = undefined
      }
      const response = draft.issue || next?.note || "Review the selection to preview changes."
      amendPreview(last, { returning: draft, ...exchange(last, query, response) })
      return
    }
    if (!known && last?.group && last.scene && info) {
      const next = sceneCommand(last.scene, query, info.frames)
      if (next) {
        compose("")
        toggle(false)
        scroll.current = true
        const response = next.note || "Review your selection before editing."
        amendPreview(last, { scene: next, ...exchange(last, query, response) })
        return
      }
    }
    const setup = known ? undefined : setupRequest(query)
    if (setup) {
      if(book.temporary){
        compose("")
        append({text:"Start a saved conversation to keep instructions, examples or a project on this Mac."})
        return
      }
      toggle(false)
      showShelf(setup)
      return
    }
    if (!known && /^(?:show|open)(?: my)? (?:chats|conversations|chat history)[.!?]?$/i.test(query)) {
      compose("")
      openShelf()
      return
    }
    if (!known && /^(?:start (?:a )?)?new (?:chat|conversation)[.!]?$/i.test(query)) {
      await reset()
      return
    }
    if (!known && past.length && !messages.some(b=>b.proof) &&
      /^(?:try (?:that|it) again|preview (?:the |my )?(?:last|previous) (?:look|edit|changes)|use the last look)[.!?]?$/i.test(query)) {
      const saved = past.findLast(t => t.changes)
      if (saved) { compose(""); remember(query); return repreview(saved,query) }
    }
    if (!known && past.length && !messages.some(b=>b.proof) &&
      /^(?:try |show me |make it )?(?:half|a little less|less|halve|dial back|reduce)\b/i.test(query) &&
      !/\b(?:all|rest|others|photos|shoot|set|group|selected|except)\b/i.test(query)) {
      const saved = past.findLast(t => t.changes)
      if (saved?.changes && saved.frame === active?.id) {
        const revise = revisionRequest(query, { takes: [saved.changes], take: 1 })
        if (revise && "changes" in revise && reusable(revise.changes)) {
          compose("")
          remember(query)
          return repreview({...saved, changes:revise.changes}, query)
        }
      }
    }
    if (!known && past.length && /^(?:where were we|what were we doing)[.?!]?$/i.test(query)) {
      const previous = past.findLast(t => t.role === "user")
      compose("")
      append({question:query,text:""})
      append({text:previous ? "You last asked “"+previous.text+"”. Saved previews need a new review before you apply them." : "Scroll up to see the saved conversation.", savedLink:lastBookmark(turns)})
      return
    }
    if (!known) {
      const pending=last?.type==="apply" && last.proof && (last.plan?.control==="reference" || last.plan?.control==="profile") ? last : undefined
      const source = pending?.plan ?? refPhoto
      const scoped = scopedMatch(query)
      const match = scoped ?? selectiveRequest(query)
      const part = partReply(query)
      const keep = keepClause(query)
      const hasBrief = !!(book.context.layers.length>1 || book.current.setup.instructions || book.context.profile || book.context.examples.length)
      const message=(text:string)=>{
        compose("")
        if (pending) amendPreview(pending,{reviewError:text})
        else {append({question:query,text:""}); append({text})}
      }
      if (match?.reference && !refPhoto && book.context.examples.length !== 1) {
        message("Add a reference photo or specify one of your numbered examples.")
        return
      }
      if (match && !(match.reference && refPhoto)) {
        if (!hasBrief) {
          message("Choose an example or editing profile in Chat settings first.")
          return
        }
        compose("")
        remember(query)
        return tryLook(match.index??0, query,match.part,match.extra,scoped?.set)
      }
      if (scoped && refPhoto) {
        compose("")
        remember(query)
        return send(query, {...refPhoto,...scoped.set,briefSet:true,matchPart:scoped.part,
          preserve:protection([...(refPhoto.preserve||[]),...scoped.extra])})
      }
      if ((part || keep || match?.reference) && source) {
        if (pending && pending.target!==active?.id) {
          message("Return to the preview photo to change this match.")
          return
        }
        const selected = match?.reference ? refPhoto : source
        if (!selected || !active) {
          message("Choose a photo first.")
          return
        }
        compose("")
        remember(query)
        return send(query, {...selected, target:active.id,
          preserve:protection([...(selected.preserve||[]),...(match?.extra??keep??[])]),
          matchPart:match?.part??part??selected.matchPart})
      }
      if (part && hasBrief && !last?.type){
        compose("")
        remember(query)
        return tryLook(-1,query,part)
      }
      if (ambiguousMatch(query)) {
        message("Which settings should stay unchanged? Use one example and one set at a time, like “Match only the light from example 1 on the reception photos.”")
        return
      }
    }
    if (!known && (book.context.layers.length > 1 || book.current.setup.instructions || book.context.profile || book.context.examples.length)) {
      const intent = recognition(query)
      if (intent) { compose(""); remember(query); return tryLook(intent.index,query) }
    }
    const intent = !known && intentionalLight(query)
    if (!known && !intent && last?.type === "apply" && canRevise(last.proof, last.plan)) {
      const revision = revisionRequest(query, last.proof, last.variations?.trail,
        displayedTake(last.proof), last.variations?.against)
      if (revision) {
        if (last.proof.total > 1 && ("changes" in revision || "add" in revision) &&
          /\b(?:this (?:one|image|frame|photo)|only (?:her|him|this)|just (?:her|him|this)|the others|except|excluding)\b/i.test(query)) {
          amendPreview(last, { reviewError: "This preview covers a set. Dismiss it and open one photo to change only that frame." })
          return
        }
        await revisePreview(last, revision, query)
        return
      }
    }
    const colorScope = known ? known.intent === "colorSet" ? known.scope : undefined : colorSampleQuestion(query)
    if (colorScope === "shoot" || colorScope === "shortlist" || colorScope === "stars" || colorScope === "story") {
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, { reviewError: "Finish or dismiss this proposal before checking the sample." })
        return
      }
      toggle(false)
      compose("")
      if (!sid) append({ text: "Open a shoot to check Lightroom color." })
      else setSamples({ scope: colorScope, sid, review: known?.id })
      return
    }
    const readiness = !known && readinessQuestion(query)
    if (readiness) {
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, { reviewError: "Finish or dismiss the proposal before checking Lightroom readiness." })
        return
      }
      compose("")
      toggle(false)
      if (!sid) {
        append({ text: "Open a shoot to check which photos are ready for Lightroom." })
        return
      }
      append({ question: query, text: "" })
      work("Checking Lightroom settings")
      try {
        const report = await api<Readiness & {checkFirst: string[]; selection?: string[]}>(
          "/studio/" + sid + "/lightroom-readiness?scope=" + readiness + "&selection=true", {cache: "no-store"},
        )
        const skips = skippedFiles(report)
        const images = report.checkFirst.flatMap(id => {
          const frame = info?.frames.find(f => f.id === id)
          return frame ? [shot(frame, rev)] : []
        })
        append({
          text: scopes[readiness] + " · " + report.eligible + " of " + asCount(report.total) +
            " ready for Lightroom." + (skips.length ? " Skipping " + skips.join(", ") + "." : "") +
            brushSummary(report.faceBrushes) + colorSummary(report.lightroomColor) + colorAdvice(report.colorReview) +
            (images.length ? "\nCheck these faces first. Adobe can make them brighter at the same strength." : "") +
            "\nNo files written.",
          images,
          link: report.eligible && report.selection?.length === report.eligible
            ? ["Review the files", "/shoots/" + sid + "/write"] : undefined,
          fileSelection: report.selection,
        })
      } catch (e) {
        append({ text: messageFor(e), type: "retry", prompt: query })
      } finally {
        work("")
      }
      return
    }
    if (!known && handoffQuestion(query)) {
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, { reviewError: "Finish or dismiss the proposal to check the saved face brush." })
        return
      }
      if (!sid || !inspectionFrame || (wide && mode === "story")) {
        append({ text: "Open one catalog photo to check its Lightroom face brush." })
        return
      }
      compose("")
      known = { intent: "inspect", target: inspectionFrame }
    }
    if (!known && (soften === "photo" || faceFillQuestion(query))) {
      // Keep the attached frame even while the full-screen summary loads.
      // Never substitute the first gallery image for an unavailable attachment.
      const targetFaceFrame = focused ?? inspectionFrame
      compose("")
      toggle(false)
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, { reviewError: "Finish or dismiss the current proposal before checking this face." })
      } else if (!sid || !targetFaceFrame || (wide && mode === "story")) {
        append({ text: "Attach one edited catalog photo. I'll check the face in that photo only." })
      } else {
        if (refPhoto || book.context.preserve.includes("Exposure2012"))
          return branchIssue("Check your reference and protected exposure before adjusting a face.")
        try {
          await book.checkBrief()
          setLighting({ sid, scope: "photo", frame: targetFaceFrame, faces: soften ? "bright" : "shade",
            faceOnly: true, set: true })
        } catch (e) { branchIssue(messageFor(e)) }
      }
      return
    }
    if (!known && last?.gallery && last.gallery.sid === sid && sid) {
      const request = galleryCorrection(query, last.gallery)
      if (request) {
        compose("")
        toggle(false)
        if (typeof request === "string") append({ text: request, gallery: last.gallery })
        else setLighting({ sid, scope: last.gallery.scope, corrections: request })
        return
      }
      const view = followGallery(query)
      if (view) {
        compose("")
        toggle(false)
        revisit(last.gallery, view)
        return
      }
    }
    if (soften === "set") return checkLight(query, true)
    const galleryScope = !known && galleryQuestion(query)
    if (galleryScope && sid) {
      compose("")
      toggle(false)
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, { reviewError: "Finish or dismiss this proposal before checking the gallery." })
        return
      }
      setLighting({ sid, scope: galleryScope, gallery: galleryScope })
      return
    }
    const focus = !known && critiqueQuestion(query)
    if (focus && last?.type === "apply") {
      compose("")
      toggle(false)
      if (
        last.refine ||
        !sid ||
        !last.target ||
        active?.id !== last.target ||
        !last.proof ||
        last.proof.geometry ||
        last.proof.restored
      ) {
        amendPreview(last, {
          reviewError: last.refine
            ? "Choose which photos to refine first."
            : active?.id !== last.target
              ? "Return to the proposed photo before checking it."
              : "Compare these versions by eye. A change in framing can move the same detail.",
        })
        return
      }
      setReviewEdit({
        sid,
        frame: last.target,
        token: last.proof.token,
        filename: last.before?.name ?? active.filename,
        focus,
        count: last.proof.count,
      })
      return
    }
    const xmpCheck = known ? known.mode === "lightroomProof" : xmpProofQuestion(query)
    const colorCheck = known ? known.mode === "lightroomColor" : lightroomColorQuestion(query)
    if (known?.intent === "balance" || (!known && (xmpCheck || colorCheck || balanceQuestion(query, last?.type === "apply")))) {
      compose("")
      toggle(false)
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, { reviewError: "Finish or dismiss this proposal before opening a color check." })
        return
      }
      // Do not replace a pinned or routed frame with the first loaded photo.
      // An unready story has no reliable catalog target until its proof loads.
      const storyMode = wide && mode === "story"
      const frame = known?.target ?? (storyMode && !info ? undefined : focused ?? active?.id ?? inspectionFrame)
      let data = info
      let currentStory = story
      const opening = openingShoot.current
      if (sid && frame && opening) {
        if (openingColor.current) return
        const request = Symbol()
        openingColor.current = request
        work("Opening the shoot")
        try {
          const context = await opening
          if (openingColor.current !== request || openingShoot.current !== opening) return
          data = context[0]
          currentStory = context[1]
        } catch {
          // The existing opening request reports its failure in chat.
          return
        } finally {
          if (openingColor.current === request) {
            openingColor.current = undefined
            work("")
          }
        }
      }
      const row = data?.frames.find((f) => f.id === frame)
      if (!sid || !row) append({ text: "Attach the photo you want to check first." })
      else if (!known?.target && storyMode && currentStory?.frames.find(f => f.id === row.id)?.proof)
        append({
          text: xmpCheck ? "Open the catalog edit to compare its XMP. Your saved story won’t change."
            : "Open the catalog edit first. White balance works on the editable photo. The saved story stays as it is.",
        })
      else if (!row.edited || row.pick === -1 || row.misfire)
        append({ text: xmpCheck ? "Attach an edited photo that hasn’t been rejected to check the XMP."
          : "Choose a non-rejected photo with a first edit so I can compare its color." })
      else
        setBalance({
          sid,
          frame: row.id,
          filename: row.filename,
          points: known?.points,
          version: known?.balanceVersion,
          lightroom: colorCheck,
          proof: xmpCheck,
          review: colorCheck || xmpCheck ? known?.id : undefined,
        })
      return
    }
    if (!known && proofQuestion(query)) {
      toggle(false)
      compose("")
      if (sid && info && last?.type === "apply" && last.proof?.samples?.length && !last.refine) {
        checkSet({ sid, proof: last.proof, scanAll: !/(?:contact|proof) sheet/i.test(query) })
      } else if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, {
          reviewError:
            "Finish the current choice. I can check a set when you have a preview for several photos.",
        })
      } else
        append({
          text: "Preview a look or an adjustment on several photos first. I can then compare each one before you apply it.",
        })
      return
    }
    const request = !known ? relatedQuestion(query) : undefined
    if (request || known?.intent === "related" || (!known && unresolvedRelated(query))) {
      toggle(false)
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, {
          reviewError: "Finish or dismiss the current proposal before searching for related photos.",
        })
        return
      }
      compose("")
      const spec = known
        ? agentSearch(known)
        : request && inspectionFrame
          ? { ...request, frame: inspectionFrame, like: [], avoid: [] }
          : undefined
      if (!sid || !spec) {
        append({
          text: !inspectionFrame
            ? "Attach a photo from the shoot first."
            : "I couldn’t match that search. Try “More like this in my shortlist” or “Show me the same moment.”",
        })
        return
      }
      // A request can arrive before the first summary. Keep the exact editor
      // frame and scope. A closed or replaced chat must never open a late grid.
      if (!info) {
        const opening = openingShoot.current
        if (!opening) {
          append({ text: "Reopen Studio to load the photos in this shoot." })
          return
        }
        work("Opening the shoot")
        try {
          const [data] = await opening
          if (openingShoot.current !== opening) return
          if (!data.frames.some((f) => f.id === spec.frame)) {
            append({ text: "Choose a photo from this shoot and try again." })
            return
          }
        } catch {
          // The original request reports the failure in chat.
          return
        } finally {
          work("")
        }
      }
      setSearch({ sid, spec })
      return
    }
    if (intent) {
      compose("")
      toggle(false)
      if (last?.type && !["done", "undo", "retry"].includes(last.type)) {
        amendPreview(last, {
          reviewError: "Finish or dismiss the pending proposal before keeping the current light.",
        })
      } else if (wide && mode === "story") {
        append({
          text: "For a saved proof, ask “Check face lighting in my saved story.” You can keep its light there.",
        })
      } else if (!sid || !inspectionFrame) {
        append({ text: "Attach the photo you mean first. I’ll check just that photo." })
      } else {
        setLighting({ sid, scope: "photo", faces: intent, frame: inspectionFrame })
      }
      return
    }
    if (known?.intent === "gallerySet") {
      if (sid && known.job && known.group?.length && fixTopic(known.topic) &&
          (known.care === "standard" || known.care === "highlights" || known.care === "face" || known.care === "faceDim")) {
        setLighting({sid, scope: "group", corrections: {
          proposal: known.job, topic: known.topic, care: known.care, expected: known.group,
        }})
        toggle(false)
      } else append({text:"Check the gallery with your agent again."})
      return
    }
    if (known?.intent === "faceSet") {
      if (
        sid &&
        known.scope === "group" &&
        known.group?.length &&
        (known.care === undefined || (known.care === "face" && known.mode === "shade") ||
          (known.care === "faceDim" && known.mode === "bright")) &&
        ["all", "shade", "bright"].includes(known.mode ?? "")
      ) {
        if (known.care === "face" || known.care === "faceDim") {
          if (book.context.preserve.includes("Exposure2012")) {
            append({ text: "Exposure is protected in this chat. No face brushes were added." })
            return
          }
          await book.checkBrief()
        }
        setLighting({ sid, scope: "group", faces: known.mode as FaceMode, set: true, group: known.group,
          faceOnly: known.care === "face" || known.care === "faceDim" })
        toggle(false)
      } else append({ text: "Ask the agent to choose the photos again." })
      return
    }
    const faceScope = known ? undefined : faceLightQuestion(query)
    if (!known && ((!faceScope && unresolvedLightSet(query)) || (faceScope?.set && !sid))) {
      compose("")
      const text = !sid
        ? "Open a shoot first. Then ask me to check the light on faces."
        : "I can’t safely match that request. Try “Fix dark faces in my shortlist” and choose individual photos. Saved story previews stay read-only."
      if (last?.type && !["done", "undo", "retry"].includes(last.type))
        amendPreview(last, { reviewError: text })
      else append({ text })
      return
    }
    if (faceScope?.set && last?.type && !["done", "undo", "retry"].includes(last.type)) {
      amendPreview(last, {
        reviewError: "Finish or dismiss this proposal before previewing the lighting set.",
      })
      return
    }
    const lightingScope = !known && (faceScope?.scope ?? lightingQuestion(query))
    if (lightingScope && sid) {
      compose("")
      toggle(false)
      setLighting({
        sid,
        scope: lightingScope,
        faces: faceScope?.faces,
        kept: faceScope?.kept,
        set: faceScope?.set,
      })
      return
    }
    const localQuestion = !known && detailQuestion(query)
    if (localQuestion) {
      compose("")
      inspectArea(localQuestion)
      return
    }
    const typed = !known
    const samePhoto = last?.target && active?.id === last.target
    const existing = last?.histogram ?? last?.analysis
    const explain =
      !known &&
      existing &&
      samePhoto &&
      /^(?:what does (?:this|that|it) mean|explain (?:this|that|it)|how (?:do i|should i) read (?:this|that|it))[?.!]*$/i.test(
        query,
      )
    if (explain && last) {
      compose("")
      scroll.current = true
      const read = { ...existing, explain: true }
      amendPreview(last, last.histogram ? { histogram: read } : { analysis: read })
      return
    }
    const meter = !known || known.intent === "inspect" ? meterQuestion(query) : undefined
    if (meter && !(last?.type === "apply" && last.proof && last.target && samePhoto))
      known = { intent: "inspect" }
    if (
      (!known || known.intent === "inspect") &&
      last?.type === "apply" &&
      last.plan &&
      last.proof &&
      last.target &&
      active?.id === last.target
    ) {
      const reply = query
        .toLowerCase()
        .replace(/[.?!]+$/, "")
        .trim()
      if (meter || known?.intent === "inspect") {
        compose("")
        scroll.current = true
        // A channel question changes how we read the visible proof. Its RGB and
        // luma bins arrived together. A second response can race a manual tap.
        // New proofs and sample changes fetch their own bins via carryMeter.
        if (meter && last.histogram?.light && last.histogram.edges) {
          amendPreview(last, { histogram: { ...last.histogram, ...meter } })
          return
        }
        work("Reading the proposed edit")
        try {
          const histogram = await post<Analysis>(sid + "/adjust", {
            action: "histogram",
            token: last.proof.token,
            frame: last.target,
          })
          amendPreview(last, { histogram: { ...histogram, ...meter }, reviewError: undefined })
        } catch (e) {
          amendPreview(last, { reviewError: messageFor(e), histogram: undefined })
        } finally {
          work("")
        }
        return
      }
      if (last.plan.control === "profile" && last.plan.scope === "group") {
        if (
          last.refine &&
          /^(?:just |only )?(?:this one|this photo|this frame|this one only|all of them|all|the whole set|everyone|all reviewed photos)$/.test(
            reply,
          )
        ) {
          compose("")
          await refineProfile(last, last.refine, reply.includes("this"))
          return
        }
        if (last.refine && /^(cancel|never mind|nevermind|forget it)$/.test(reply)) {
          compose("")
          amendPreview(last, { refine: undefined })
          return
        }
        const isTweak =
          /\b(too|brighter|darker|warmer|cooler|softer|punchier|contrast|vibrance|saturation|clarity|texture|tint|ev|stops?|kelvin|highlights|shadows|raise|push|pull|lift|cool|warm|exposure|temp|wb|exp|sat|brighten|darken)\b|\d(?:ev|k)\b/.test(
            reply,
          )
        if (
          isTweak &&
          !/\b(?:export|deliver|apply|profile|why|how|what|find|show|undo|history|story|scene|shoot|reception|ceremony|flagged|stars?|others|rest|background|faces?|subject|people|mask|skin)\b/.test(
            reply,
          )
        ) {
          compose("")
          const one = /\b(?:this|that) (?:one|frame|photo|image|picture)\b/.test(reply)
          const all = /\b(?:all of (?:these|them)|the whole set|all reviewed photos)\b/.test(reply)
          if (one && all) {
            amendPreview(last, { reviewError: "Choose this frame or the reviewed set." })
            return
          }
          const request = reply
            .replace(/(?:for |on |across )?(?:all of (?:them|these)|the whole set|all reviewed photos)/g, "")
            .replace(
              /^(?:just |only )?(?:this|that) (?:one|frame|image|photo)(?: is|'s| looks| feels)?[, ]+/,
              "",
            )
            .trim()
          work("Checking your adjustment")
          let parsed: Plan
          try {
            parsed = await askStudio(request, false)
          } catch (e) {
            amendPreview(last, { reviewError: messageFor(e) })
            return
          } finally {
            work("")
          }
          const moves =
            parsed.changes ||
            (parsed.control && parsed.delta && info?.limits[parsed.control]
              ? { [parsed.control]: parsed.delta }
              : undefined)
          if (parsed.intent !== "adjust" || parsed.scope !== "frame" || !moves) {
            amendPreview(last, {
              reviewError: parsed.answer || "Try a change to the light, color or detail.",
            })
            return
          }
          const correction = { text: query, moves }
          if (one || all || last.proof.count === 1) {
            await refineProfile(last, correction, one || last.proof.count === 1)
          } else {
            scroll.current = true
            amendPreview(last, { refine: correction, reviewError: undefined })
          }
          return
        }
      }
      const examples = last.proof.samples || []
      const next = examples[(examples.indexOf(last.target) + 1) % examples.length]
      if (
        /^(?:show (?:me )?(?:the )?)?(?:another|next)(?: one| example| photo| frame)?$/.test(reply) &&
        next &&
        examples.length > 1
      ) {
        compose("")
        await changeExample(next)
        return
      }
      if (
        last.plan.scope === "group" &&
        last.proof.frames.length > 1 &&
        /^(?:skip (?:this|that)(?: one| photo)?|leave (?:this|that)(?: one| photo)? out|exclude (?:this|that)(?: one| photo)?)$/.test(
          reply,
        )
      ) {
        compose("")
        const group = last.proof.frames.filter((id) => id !== last.target)
        const perPhoto = { ...last.plan.perPhoto }
        delete perPhoto[last.target]
        await send("Leave out " + active.filename, { ...last.plan, group, perPhoto, target: group[0] })
        return
      }
      if (last.plan.control === "profile" || last.plan.control === "reference") {
        const m = reply.match(
          /^(?:(?:try|show me|set it to|at|how about|what about|make it|use) )?(\d{1,3})\s*(?:%|percent)(?: strength)?$/,
        )
        const amount = /^(?:make it |try |at |what about )?half (?:strength|as strong|as much)$/.test(reply)
          ? reply.endsWith("strength")
            ? 50
            : Math.max(1, Math.round((last.plan.strength || 100) / 2))
          : /^(?:try |at )?full strength$/.test(reply)
            ? 100
            : m
              ? Number(m[1])
              : null
        if (amount !== null) {
          compose("")
          if (amount < 1 || amount > 100) {
            write((prev) => [
              ...prev.slice(0, -1),
              { ...last, reviewError: "Choose a strength from 1% to 100%." },
            ])
            return
          }
          await send("Try " + amount + "%", { ...last.plan, strength: amount, target: last.target })
          return
        }
      }
    }
    if (
      !known &&
      /^(undo|undo that|undo (the |my )?last (change|edit)|go back one step)[.!]?$/i.test(query)
    ) {
      compose("")
      if (last?.type === "apply") {
        append({ text: "Preview dismissed. Nothing changed." })
        return
      }
      if (last?.type === "restoreEyes") {
        await perform(last)
        return
      }
      if (!info?.undo) {
        append({ text: "There’s no Studio edit to undo." })
        return
      }
      const prior = messages.findLast(
        (b) => b.type === "undo" && (b.lightReceipt?.token ?? b.proof?.token) === info.undo?.token,
      )
      if (prior?.lightReceipt) {
        await perform(prior)
        return
      }
      if (prior?.proof && prior.proof.count === 1 && prior.target === active?.id) {
        await perform(prior)
        return
      }
      append({
        text:
          "Your last change affects " + asCount(info.undo.count) + ". Use Undo in the editor to restore it.",
      })
      return
    }
    if (
      !known &&
      offer &&
      (level !== "quiet" || /apply|same (style|look)/i.test(query)) &&
      /^(yes|yes please|sure|please do|the entire set|the whole set|do it|(?:please )?apply (it |this |the same (?:style|look) )?to (?:the rest of )?(the |my |your )?(?:photos|images|set)|apply (it |this |the same style )?to (the |my )?(entire set|whole set|all|all photos|whole shoot|entire shoot|flagged photos)|same (style|look) on (all|the whole set))[.!]?$/i.test(
        query,
      )
    ) {
      compose("")
      extend(/flagged/i.test(query) ? "shortlist" : "shoot")
      return
    }
    scroll.current = true
    if (typed) {
      compose("")
      remember(query)
    }
    toggle(false)
    browse(false)
    if (
      !known &&
      last?.type === "apply" &&
      /^(yes|looks great|apply|apply it|save it|looks good|go ahead)[.!]?$/i.test(query)
    ) {
      write((prev) => [...prev.slice(0, -1), { ...last, text: "Choose Apply below to save the preview." }])
      return
    }
    const target = known?.target || active?.id || focused
    append({ question: query, text: "", target })
    work("Checking your shoot")
    try {
      let plan: Plan
      const aboutFrame =
        /^(why|how|is|was|where)\b.*\b(this|that|it)\b.*\b(story|album|chosen|included|selected)\b/i.test(
          query,
        ) ||
        /^why (did you (choose|include|select) )?this( one| photo| frame)?[?.!]?$/i.test(query) ||
        /\b(show|compare)\b.*\b(nearby frames|story alternatives|nearby alternatives)\b/i.test(query)
      const useRefLook =
        refPhoto &&
        /^(match|use (the|this|my) (reference|look)|try (this|the) look|make it like|same look|like this)/i.test(
          query,
        ) &&
        !/library|brightness/i.test(query)
      const profiles =
        /^try .+? on (?:my |the )?story\b/i.test(query) ||
        (/\bprofiles?\b/i.test(query) &&
          /^(?:(?:can you|could you|please|now) )*(?:make|save|turn|create|build|list|show|open|browse|try|preview|use|apply|my|studio|profiles)\b/i.test(
            query,
          ))
      const localTools =
        /^(?:(?:can you|could you|please|hey) )*(?:re-?cull|cull|choose the best|pick the best|help me choose|flag the best)\b/i.test(query) ||
        /\b(?:unfinished|unedited|need (?:a first edit|edits|editing)|exposure|highlights?|shadows?|temperature|temp|kelvin|contrast|saturation|vibrance|ev|wb|texture|clarity|tint|stops?|dress|dodge|burn)\b|\d(?:k|ev)\b/i.test(
          query,
        ) ||
        /\b(export|deliver|name|rename|jpe?gs?|tiffs?|exports|exported copies|history|lineage|past edits?|earlier versions?|what changed|what profile|what edits|what did (you|we|i) change|how was this edited|how did (you|we) edit|grid|masonry|layout|collage|borders?|aspect ratio|resize|photoshop|psd|noise|denoise|dust|filters?|blemish|skin|face swap|swap .*face|\d{2,5}\s*[×x]\s*\d{2,5})\b/i.test(
          query,
        )
      const help =
        localTools ||
        profiles ||
        known ||
        aboutFrame ||
        /^(what (should|next|would)|how can i improve|can you (erase|crop|fix|swap|straighten|make|brighten|edit))|preferences|my saved style/i.test(
          query,
        )
          ? undefined
          : answerGuide(query, sid, target)
      if (help && !useVision && !(online && /^what can you do/i.test(query))) {
        append(help)
        return
      }

      const styleRequest = airy.test(query) || fullSet.test(query)
      if (known) plan = known
      else if (!online && styleRequest) plan = localFollowUp(query,turns)!
      else if (online && (useVision || styleRequest || (!profiles && !localTools && !useRefLook &&
        !/^(?:now )?(?:export|deliver|rename) |^(?:more|less|half|again)\b/i.test(query) && last?.type!=="apply"))) {
        const context = contextKey.current
        work(useVision ? "Looking at this photo" : "Planning with OpenAI")
        if (useVision && target!==active?.id) throw Error("Choose the photo again before sharing its preview.")
        const images = useVision && active ? [await assistantImage(shot(active,rev).url)] : undefined
        if (context !== contextKey.current) return
        const result = await directStudio({prompt:query,history:recentRequests(turns),images,edited:!!active?.edited})
        if (context !== contextKey.current) return
        if (result.intent==="balance") {
          append({text:"Check the current photo’s white balance and compare neutral tones.",plan:{intent:"balance",target},target})
          return
        }
        plan = result
        if (plan.intent==="adjust") plan.query=query
      } else if (
        /^(?:now )?(?:export|deliver|rename) (?:those|them|these|what (?:you|we|i) just edited|the last edit)(?: |$)/i.test(
          query,
        )
      ) {
        const recent = messages.findLast(
          (msg) => msg.type === "undo" && msg.proof?.token === info?.undo?.token,
        )
        const parsed = await askStudio(query, false)
        if (
          parsed.intent !== "delivery" ||
          parsed.section ||
          parsed.scope !== "choose" ||
          !recent?.proof?.frames.length
        ) {
          append({ text: "Choose the photos to export first. I couldn’t confirm the last edited set." })
          return
        }
        plan = { ...parsed, scope: "group", group: recent.proof.frames }
      } else if (profiles || localTools) plan = await askStudio(query, false)
      else if (useRefLook && refPhoto) {
        const parsed = await askStudio(query, false)
        plan =
          parsed.intent === "group" || (parsed.intent === "help" && parsed.answer)
            ? parsed
            : {
                ...refPhoto,
                scope: parsed.scope || "frame",
                extras: parsed.extras,
                strength: /slight|subtle|little/i.test(query) ? 35 : /strong|full/i.test(query) ? 100 : 70,
              }
      } else if (aboutFrame) plan = { intent: "storyFrame" }
      else if (
        last?.plan?.intent === "adjust" &&
        last.type === "apply" &&
        !last.proof?.geometry &&
        last.target === target &&
        /^(a little |slightly |a bit )?(less|more|half)( please)?[.!]?$/i.test(query)
      ) {
        const k = /more/i.test(query) ? 1.5 : 0.5
        const scale = (v: number) => +(v * k).toFixed(2)
        plan = {
          ...last.plan,
          ...(last.plan.control === "profile"
            ? { strength: Math.min(100, Math.max(10, Math.round((last.plan.strength || 100) * k))) }
            : last.plan.control === "reference"
              ? { strength: Math.min(100, Math.max(1, Math.round((last.plan.strength || 70) * k))) }
              : last.plan.changes
                ? {
                    changes: Object.fromEntries(
                      Object.entries(last.plan.changes).map(([n, v]) => [n, scale(v)]),
                    ),
                  }
                : { delta: scale(last.plan.delta || 0) }),
        }
      } else if (
        last?.plan?.intent === "adjust" &&
        last.target === target &&
        /^(same|do|try|use|apply).*(scene|flagged|five.star|story|whole shoot|every photo)/i.test(query)
      ) {
        const scope = (await askStudio(query, false)).scope
        if (last.plan.scope === "group" || last.plan.id || last.plan.afterExport) {
          append({ text: "That would change the reviewed photos. Start a new request for that set." })
          return
        }
        plan = { ...last.plan, scope, profileSet: last.plan.control === "profile" && scope !== "frame" }
      } else if (/in (this|my|the) story/i.test(query) && /show|find/i.test(query)) {
        plan = { intent: "story", count: 40 }
      } else plan = await askStudio(query, false)
      if (!known) {
        const set = proposedSet(plan,query,info?.frames || [])
        if (set) {
          if (set.group.length>1000) {
            append({text:"This selection exceeds 1,000 photos. Use MCP: prepare this shoot for editing to plan smaller batches."})
            return
          }
          append(set.group.length ? {text:[plan.answer, "Review "+asCount(set.group.length)+" before applying this look."].filter(Boolean).join(" "),group:true,plan:set}
            : {text:"No eligible photos in this selection."})
          return
        }
      }
      if (
        !known &&
        last?.type === "apply" &&
        last.plan &&
        last.target === target &&
        plan.intent === "adjust" &&
        last.proof?.proposed &&
        /(^also |^and |^but |^a (bit|little) | too[.!]?$| as well)/i.test(query) &&
        !/(less|more|half)( please)?[.!]?$/i.test(query)
      ) {
        const extra =
          plan.changes ||
          (plan.control && plan.delta && info?.limits[plan.control]
            ? { [plan.control]: plan.delta }
            : undefined)
        if (extra) {
          const match = last.plan.control === "reference" || last.plan.control === "profile"
          const changes = { ...(match ? last.plan.extras : changesFor(last.proof)) }
          for (const [k, v] of Object.entries(extra)) {
            changes[k] = +((changes[k] || 0) + v).toFixed(2)
            if (!changes[k]) delete changes[k]
          }
          plan = match
            ? { ...last.plan, extras: changes }
            : { ...last.plan, intent: "adjust", answer: undefined, changes }
        }
      }
      if (plan.intent === "reference")
        plan = refPhoto
          ? { ...refPhoto, scope: plan.scope, extras: plan.extras }
          : { intent: "help", answer: "Use the photo button below to add the look you want." }
      if (
        plan.intent === "adjust" &&
        plan.control === "reference" &&
        plan.referenceFrame &&
        plan.scope !== "group" &&
        !plan.briefSet && plan.referenceFrame === target
      ) {
        append({ text: "Choose a different photo to receive this look." })
        return
      }
      if (plan.intent === "adjust" && plan.control === "reference" && !plan.borrowed)
        setReference({ ...plan, scope: "frame", group: undefined, target: undefined, section: undefined,
          briefSet: false, reviewSet: false, sourceScope: undefined, storyVersion: undefined, perPhoto: undefined })
      if (plan.intent === "point" && !known) plan = { ...plan, query }
      if (plan.intent === "adjust") work("Rendering your comparison")
      const answer = await present(plan, query, target)
      append(answer)
      if (answer.type === "point") await point(answer.plan!)
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return
      append({ text: messageFor(e), type: "retry", prompt: query })
    } finally {
      work("")
      requestAnimationFrame(() => input.current?.focus({ preventScroll: true }))
    }
  }
  async function perform(b: Bubble) {
    if (locked) return
    scroll.current = true
    work("Working locally")
    try {
      if (b.type === "point" && b.plan) {
        await point(b.plan)
      } else if (b.type === "restoreEyes" && b.patch && b.target) {
        await api("/blink-patches/" + b.patch, { method: "DELETE" })
        refreshFlags()
        await changed([b.target])
        append({ text: b.plan?.control === "expression" ? "Expression restored." : "Eye repair undone." })
      } else if (b.type === "batch" && b.batch && b.plan) {
        const { job_id } = await post<{ job_id: string }>(sid + "/action", {
          action: "run",
          scope: b.plan.scope,
          kind: b.plan.intent,
          group: b.plan.group,
          sourceScope: b.plan.sourceScope,
          storyVersion: b.plan.storyVersion,
          token: b.batch.token,
          confirm: true,
        })
        const job = await waitJob(
          job_id,
          (j) => work(j.message || "Working on your photos"),
          new AbortController().signal,
        )
        refreshFlags()
        if (b.plan.intent === "cull" && b.afterCull && b.afterCull.sid === sid && b.afterCull.chat === book.current.id) {
          await load()
          append({type:"done",text:"Culling complete. Check the proposed shortlist before changing flags."})
          await openShortlist(b.afterCull,true)
          return
        }
        if (b.plan.intent === "starter") await changed(b.batch.ids)
        else await load()
        if (
          b.plan.scope === "group" &&
          b.plan.intent === "starter" &&
          (b.plan.control === "reference" || b.plan.control === "profile" || b.plan.changes)
        ) {
          const next = await load()
          const eligible = next.frames.filter((f) => b.plan?.group?.includes(f.id) && f.edited)
          if (!eligible.length) throw Error("No new edits were available. Check your photos.")
          if (eligible.length !== b.plan.group?.length)
            throw Error("Some first edits are missing. Review the selection before trying the change.")
          const proposal = { ...b.plan, intent: "adjust", target: eligible[0].id }
          append(await present(proposal, b.plan.query || "Match the chosen photos", eligible[0].id))
          return
        }
        append({
          text:
            b.plan.intent === "finish"
              ? String(job.result?.written) +
                " settings files saved. " +
                String(job.result?.failed) +
                " failed. In Lightroom Classic select the photos, then use Metadata → Read Metadata from File. Back up newer changes first."
              : b.plan.intent === "cull"
                ? "Your photo choices are ready to review."
                : job.result?.frames
                  ? `First edits saved for ${asCount(Number(job.result.frames))}. Ready to review.`
                  : "The first edits are ready to review.",
        })
      } else if (b.type === "swap" && b.plan) {
        const saved = await post<Story>(sid + "/story", {
          action: "swap",
          old: b.plan.target,
          new: b.plan.replacement,
          version: b.plan.version,
        })
        curate(saved)
        attach(b.plan.replacement)
        setMode("story")
        append({ text: "Story updated.", recipe: { intent: "story" } })
      } else if (b.type === "build" && b.plan) {
        const job = await post<{ job_id: string }>(sid + "/story", {
          action: "build",
          version: b.storyVersion,
          count: b.plan.count,
        })
        await waitJob(job.job_id, (j) => work(j.message || "Reading the shoot"))
        append(await present(b.plan, "show story"))
      } else if (b.type === "edit" && b.target && b.plan && b.batch) {
        const { job_id } = await post<{ job_id: string }>(sid + "/action", {
          action: "run",
          scope: "group",
          kind: "starter",
          group: [b.target],
          token: b.batch.token,
          confirm: true,
        })
        await waitJob(job_id, (j) => work(j.message || "Starting the edit"))
        notifyEditor([b.target])
        const next = await enrich(await load(), b.plan, b.target)
        append(next)
        if (next.type === "point") await point(next.plan!)
      } else if (b.type === "undo" && b.lightReceipt) {
        const result = await post<LightingReceipt>(sid + "/adjust", {
          action: "undo",
          token: b.lightReceipt.token,
          confirm: true,
        })
        append({
          type: "done",
          text:
            (b.checkedSet ? "Restored the previous edits on " : "Restored the previous lighting on ") +
            asCount(result.count) +
            ".",
        })
        await changed(result.frames).catch(() => {})
      } else if (b.proof) {
        const undo = b.type === "undo"
        if (!undo && (b.reopened || b.plan?.borrowed)) await book.checkBrief(b.plan?.borrowed?.layers)
        await post(sid + "/adjust", { action: undo ? "undo" : "apply", token: b.proof.token, confirm: true })
        notifyEditor(b.proof.frames)
        append({
          text: (undo ? "Restored " : "Updated ") + asCount(b.proof.count) + ". Your originals are safe.",
          type: undo ? "done" : "undo",
          delivery:
            !undo && b.plan?.afterExport
              ? { intent: "delivery", delivery: b.plan.afterExport, scope: "group", group: b.proof.frames }
              : undefined,
          plan: undo ? undefined : b.plan,
          proof: undo ? undefined : b.proof,
          target: b.target,
        })
        await load().catch(() => {})
      }
    } catch (e) {
      append({ text: messageFor(e) })
    } finally {
      work("")
    }
  }
  async function reviewAgent(item: Plan) {
    if (locked) return
    if (["burstChoice","shortlistPreview","flagAdditions","cull"].includes(item.intent) &&
        (refPhoto || last?.group || last?.returning || last?.lightReview ||
        (last?.type && !["done","undo","retry"].includes(last.type))))
      return branchIssue("Finish the current proposal first. Your agent request will wait.")
    if (
      (item.editRevision || ["faceSet", "gallerySet", "related", "colorSet"].includes(item.intent)) &&
      last?.type &&
      !["done", "undo", "retry"].includes(last.type)
    ) {
      amendPreview(last, {
        reviewError: "Finish this proposal first. The review is still in your agent queue.",
      })
      return
    }
    try {
      const proposal = await post<Plan>("agents", { action: "review", shoot: sid, id: item.id })
      updateAgents(await api<Session>("/studio/agents"))
      if (proposal.intent==="flagAdditions") return checkCull(actionName(proposal),"all",proposal)
      if (proposal.intent==="burstChoice") {
        if (!sid || !proposal.target || !proposal.replacement || !proposal.cullRevision ||
            (proposal.mode!=="both"&&proposal.mode!=="replace")) return branchIssue("Ask your agent to compare these photos again.")
        if (wide && !draft) setMode("cull")
        setCompareRequest({sid,chat:book.current.id,question:actionName(proposal),target:proposal.target,
          named:{intent:proposal.mode,id:proposal.replacement,revision:proposal.cullRevision}})
        return
      }
      if(proposal.intent==="shortlistPreview") {
        const opts=proposal.options
        if(!sid || !opts || !proposal.cullRevision || opts.count!==proposal.count || !Number.isSafeInteger(opts.count) ||
           !["score","timeline","variety","story","wedding","personal"].includes(opts.method)|| !["include","avoid-warnings"].includes(opts.eyes))
          return branchIssue("Ask your agent to preview the shortlist again.")
        await openShortlist({sid,chat:book.current.id,question:actionName(proposal),options:{
          count:opts.percent??opts.count,percent:opts.percent!==undefined,exact:opts.method!=="variety",spread:opts.method==="timeline"||opts.method==="personal",personal:opts.method==="personal",story:opts.method==="story" || opts.method==="wedding",wedding:opts.method==="wedding",
          avoidBlinks:opts.eyes==="avoid-warnings",agentRevision:proposal.cullRevision,mustKeep:opts.mustKeep
        }},true)
        return
      }
      if (proposal.intent === "workflow") {
        configure(proposal)
        setMode("card")
        expand(true)
      }
      const reviewFrame = proposal.target || proposal.group?.[0]
      if (
        wide && reviewFrame &&
        (proposal.editRevision || proposal.intent === "profiles" || proposal.intent === "starter" ||
          (proposal.intent === "adjust" && proposal.referenceFrame))
      ) {
        setMode("edit")
        attach(reviewFrame)
      }
      await send(actionName(proposal), proposal)
    } catch (e) {
      append({ text: messageFor(e) })
    }
  }
  const receiveRequest = useEffectEvent(() => {
    if (!open || locked || !info) return
    const id = location.state?.reviewAgent
    if (id && called.current !== id) {
      const item = pending.find((p) => p.id === id)
      if (item) {
        called.current = id
        void reviewAgent(item)
      }
      return
    }
    const request = location.state?.studioRequest
    if (!request || called.current === request.id) return
    called.current = request.id
    void send(request.query, request.plan)
  })
  useEffect(() => {
    if (!location.state?.reviewAgent && !location.state?.studioRequest) return
    const task = requestAnimationFrame(() => receiveRequest())
    return () => cancelAnimationFrame(task)
  }, [location.state, open, locked, info, agents])
  const media = viewer?.items[viewer.index]
  const options = (info?.frames || [])
    .filter((f) => !last?.returning || (!!f.edited && !f.misfire && f.pick !== -1))
    .filter((f) => f.filename.toLowerCase().includes(filter.toLowerCase()))
    .slice(0, 60)
  const related =
    story?.frames.slice(0, 4).flatMap((item) => {
      const frame = info?.frames.find((f) => f.id === item.id)
      return frame ? [storyPhoto(frame, item, story)] : []
    }) || []
  const chips: Array<[string, ComponentType, Plan]> = sid
    ? [
        [hasStory ? "Show my story" : "Build a 40-photo story", Images, { intent: "story", count: 40 }],
        [
          active ? "Preview a brighter edit" : "Show camera coverage",
          active ? SlidersHorizontal : Layers3,
          active
            ? { intent: "adjust", control: "Exposure2012", delta: 0.2, scope: "frame" }
            : { intent: "coverage" },
        ],
        [
          active ? "Show camera coverage" : "Explore my Look Library",
          active ? Layers3 : Sparkles,
          { intent: active ? "coverage" : "looks" },
        ],
      ]
    : [
        ["Start with my portfolio", Images, { intent: "looks" }],
        ["Build a card workflow", Layers3, { intent: "workflow", mode: "edit-story", count: 40 }],
      ]
  const start = () => {
    show(true)
    scroll.current = true
  }
  function full(items: Media[], index: number) {
    view({ items, index })
    toggle(false)
  }
  function follow(link: string, selection?: string[]) {
    if (locked) return
    close()
    nav(link, selection ? {state: {selection}} : undefined)
  }
  const canFollow =
    !!last?.plan &&
    last.plan.intent === "adjust" &&
    last.type === "apply" &&
    last.target === active?.id &&
    !last.proof?.geometry &&
    last.plan.control !== "history" &&
    last.plan.control !== "match"
  function reviewGroup(plan: Plan, group: string[]) {
    if (plan.reviewSet) {
      const target = plan.editRevision && active && group.includes(active.id) ? active.id : group[0]
      const follow = { ...plan, group, scope: "group", target, reviewSet: false, manualGroup:false }
      attach(target)
      void send("Review " + asCount(group.length), follow)
      return
    }
    if (plan.intent === "delivery") {
      append({ text: "Export copies", delivery: { ...plan, group } })
      return
    }
    const first = info?.frames.find((f) => group.includes(f.id) && f.edited)
    const fresh = info?.frames.some((f) => group.includes(f.id) && !f.edited)
    void send(fresh ? "Check the first edits" : "Preview on " + asCount(group.length), {
      ...plan,
      intent: fresh ? "starter" : "adjust",
      group,
      target: first?.id,
      scope: "group",
    })
  }
  const matchChosen = useEffectEvent(() => {
    if (!matchRequest || locked) return
    queueMatch(undefined)
    if (sid !== matchRequest.sid || !open) return
    const plan = matchRequest.plan
    void send(
      plan.intent === "starter"
        ? "Review first edits"
        : plan.query || "Preview the reference look on " + asCount(plan.group!.length),
      plan,
    )
  })
  useEffect(() => {
    if (!matchRequest || locked) return
    const task = requestAnimationFrame(() => matchChosen())
    return () => cancelAnimationFrame(task)
  }, [matchRequest, locked])
  function extend(scope: string) {
    const original = offer?.proof
    if (!original || !offer?.plan) return
    const done = new Set(original.frames)
    const group =
      info?.frames
        .filter(
          (f) =>
            !done.has(f.id) &&
            f.pick !== -1 &&
            !f.misfire &&
            f.id !== offer.plan?.referenceFrame &&
            f.id !== offer.plan?.exclude &&
            (scope === "shoot" || f.pick === 1),
        )
        .map((f) => f.id) || []
    if (!group.length) {
      append({ text: "All eligible photos already have this edit." })
      return
    }
    const proposal: Plan =
      offer.plan.control === "reference" || offer.plan.control === "profile"
        ? offer.plan
        : {
            intent: "adjust",
            changes: changesFor(original),
            borrowed: offer.plan.borrowed,
            preserve: original.preserve,
            answer: "Try the same changes on the other photos.",
          }
    const first = info?.frames.find((f) => group.includes(f.id) && f.edited)
    if (!first || info?.frames.some((f) => group.includes(f.id) && !f.edited)) {
      append({
        text: "Check which photos to include. I’ll ask before starting any new edits.",
        group: true,
        plan: {
          ...proposal,
          scope: "group",
          group,
          exclude: offer.target,
          alreadyEdited: original.frames,
          referenceFrame:
            proposal.referenceFrame || (!proposal.image && !proposal.referenceId ? offer.target : undefined),
        },
      })
      return
    }
    void send("Preview on the other " + asCount(group.length), {
      ...proposal,
      scope: "group",
      group,
      target: first.id,
    })
  }
  const side = left ? "left" : "right"
  function revisit(card: GalleryCard, view: GalleryView) {
    if (card.sid !== sid || locked || last?.gallery !== card) return
    setLighting({sid:card.sid,scope:card.scope,gallery:card.scope,resume:{job:card.job,view,protect:card.protect,faceOnly:card.faceOnly}})
  }
  function lightingApplied(receipt: LightingReceipt) {
    setLighting(undefined)
    scroll.current = true
    const brushed = !!lighting?.faceOnly || !!brushReview
    const softened = receipt.softened === true || (!!lighting?.faceOnly && lighting.faces === "bright")
    append({
      type: "undo", lightReceipt: receipt, brushed, softened, brushAnchor: active?.id,
      foundGroup: brushed ? receipt.frames : undefined,
      text: softened
        ? (brushReview ? "Softened the adjustment on " : "Toned down face brightness on ") +
          asCount(receipt.count) + ". Whole-photo sliders are unchanged. No files exported."
        : brushReview
        ? "Reduced face light on " + asCount(receipt.count) + ". The brush stayed in place. No files exported."
        : brushed && lighting?.scope !== "photo"
        ? "Added a face brush to " + asCount(receipt.count) + ". Whole-photo sliders are unchanged. No files exported."
        : "Updated lighting on " + asCount(receipt.count) + ". You can still adjust each photo in Edit. No files exported.",
    })
    void changed(receipt.frames).catch(() => {})
  }
  async function verifyFaceEdit() {
    if (refPhoto || book.context.preserve.includes("Exposure2012"))
      throw new Error("Check the reference and protected exposure before adjusting a face.")
    await book.checkBrief()
  }
  function lightingPanel(lighting: NonNullable<typeof lightingRequest>, seed?: GalleryFocus) {
    const sid = lighting.sid
    return (
        <StudioLighting
          seed={seed}
          sid={sid}
          start={seed?.scope ?? lighting.scope}
          faceStart={seed?.faces ? "all" : lighting.faces}
          keptStart={seed?.kept ?? lighting.kept}
          setStart={lighting.set}
          faceOnly={lighting.faceOnly}
          groupFrames={lighting.group}
          sourceScope={lighting.sourceScope}
          verify={lighting.faceOnly ? verifyFaceEdit : undefined}
          applied={lightingApplied}
          frame={lighting.frame}
          share={(frame, note) => {
            setLighting(undefined)
            scroll.current = true
            append({ text: note, target: frame })
          }}
          readOnly={!!last?.type && !["done", "undo", "retry"].includes(last.type)}
          close={seed?.back ?? (() => setLighting(undefined))}
          review={({ photo, proof, control, delta, note }) => {
            setLighting(undefined)
            attach(photo.id)
            if (wide) setMode("edit")
            scroll.current = true
            append({
              type: "apply",
              target: photo.id,
              proof,
              text: note,
              plan: { intent: "adjust", scope: "frame", target: photo.id, control, delta },
              before: { id: photo.id, name: photo.name, url: "data:image/jpeg;base64," + photo.image },
            })
          }}
        />
    )
  }

  return (
    <div
      className="sy-chat"
      ref={region}
      data-open={open}
      data-overlay={
        !!(
          capture ||
          borrowing ||
          shelf ||
          colorSet ||
          balance ||
          critique ||
          timeCheck ||
          alternatives ||
          shortlist ||
          brushReview ||
          proofSet ||
          moments ||
          lighting ||
          detail ||
          paint ||
          repair ||
          expression ||
          layout ||
          (delivery && delivery.sid === sid)
        )
      }
      data-drop={drop}
      onDragOver={(e) => {
        if (open && sid && e.dataTransfer.types.includes("Files")) {
          e.preventDefault()
          e.stopPropagation()
          dropping(true)
        }
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) dropping(false)
      }}
      onDrop={(e) => {
        if (open && sid) {
          e.preventDefault()
          e.stopPropagation()
          dropping(false)
          if (e.dataTransfer.files[0]) void matchPhoto(e.dataTransfer.files[0])
        }
      }}
      onPaste={(e) => {
        const image = e.clipboardData.files[0]
        if (image && sid) {
          e.preventDefault()
          void matchPhoto(image)
        }
      }}
      data-side={side}
      data-place={workspace || "library"}
      data-wide={open && wide}
      onKeyDown={(e) => {
        if (
          capture ||
          borrowing ||
          shelf ||
          colorSet ||
          balance ||
          critique ||
          timeCheck ||
          alternatives ||
          shortlist ||
          brushReview ||
          proofSet ||
          moments ||
          lighting ||
          detail ||
          paint ||
          repair ||
          expression ||
          layout ||
          (delivery && delivery.sid === sid)
        )
          return
        if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.code === "KeyJ") {
          e.preventDefault()
          e.stopPropagation()
          if (open && wide) close()
          else {
            show(true)
            expand(true)
          }
          return
        }
        if (e.key === "Escape") {
          e.preventDefault()
          if (viewer) view(undefined)
          else if (menu) toggle(false)
          else if (picker) browse(false)
          else if (wide && !draft && !stageBusy) expand(false)
          else close()
        }
        if (viewer && (e.key === "ArrowLeft" || e.key === "ArrowRight"))
          goto(viewer.index + (e.key === "ArrowRight" ? 1 : -1))
        if (e.key !== "Tab") e.stopPropagation()
      }}
    >
      {capture && (
        <StudioCapture
          draft={capture}
          frames={info?.frames ?? []}
          rev={rev}
          shoot={sid}
          book={book}
          close={closeAssistant}
        />
      )}
      {borrowing && (
        <StudioBorrow
          book={book}
          shoot={sid}
          frames={info?.frames ?? []}
          rev={rev}
          picker={borrowing}
          preview={previewBorrowed}
          close={() => pickLook(undefined)}
        />
      )}
      {shelf && <ConversationShelf book={book} shoot={sid} name={shootName || ""} frames={info?.frames || []}
        start={startChat} close={()=>showShelf(undefined)} edit={shelf!=="list" && shelf!=="reviews"}
        resumeReview={shelf==="reviews" ? reopenDraft : undefined}
        proposal={typeof shelf==="object"?shelf:undefined}
        refresh={row=>startChat(row,turns,false,active?.id)}/>}
      {!open && (
        <button
          className="sy-fab"
          aria-label="Ask Studio"
          aria-keyshortcuts="Meta+Shift+J"
          title="Ask Studio  ⇧⌘J"
          onClick={start}
          ref={launcher}
        >
          <Sparkles size={22} strokeWidth={1.7} />
          <span>Studio</span>
          {pending.length > 0 && <i />}
        </button>
      )}
      {open && critique && (
        <StudioCritique
          key={critique.token + critique.frame}
          request={critique}
          level={level}
          close={() => setReviewEdit(undefined)}
          point={(end) => {
            const { sid, frame, token } = critique
            setReviewEdit(undefined)
            setDetail({ sid, frame, token, end })
          }}
          applied={(receipt) => {
            setReviewEdit(undefined)
            scroll.current = true
            append({
              type: "undo",
              checkedSet: true,
              lightReceipt: receipt,
              text: "Applied the gentler edit to " + critique.filename + ". Your original is safe.",
              delivery: last?.plan?.afterExport
                ? {
                    intent: "delivery",
                    delivery: last.plan.afterExport,
                    scope: "group",
                    group: receipt.frames,
                  }
                : undefined,
            })
            void changed(receipt.frames).catch(() => {})
          }}
        />
      )}
      {open && colorSet && <StudioColorSet request={colorSet} close={() => setSamples(undefined)}
        applied={receipt => {
          setSamples(undefined)
          scroll.current = true
          append({
            type: "undo", checkedSet: true, lightReceipt: receipt,
            text: (receipt.matched ? "Saved XMP color choices for " : "As Shot is selected for ") + asCount(receipt.count) +
              ". Studio edits are unchanged. Finish in Lightroom will review the files before writing.",
          })
          void changed(receipt.frames).catch(() => {})
        }} />}
      {open && balance && (
        <StudioBalance
          key={balance.sid + ":" + balance.frame + ":" + (balance.review ?? "")}
          request={balance}
          close={() => setBalance(undefined)}
          applied={(receipt) => {
            setBalance(undefined)
            attach(balance.frame)
            if (wide) setMode("edit")
            scroll.current = true
            append({
              type: "undo",
              checkedSet: true,
              lightReceipt: receipt,
              text: receipt.lightroomColor
                ? balance.filename + " · " + (receipt.lightroomColor === "faces" ? "Face adjustments" : receipt.lightroomColor === "balanced" ? "Balanced light" : receipt.lightroomColor === "matched" ? "Refined white balance" : receipt.lightroomColor === "asShot" ? "As Shot" : "Studio white balance") +
                  " selected for Lightroom. Your Studio edit is unchanged. No files written."
                : "Updated white balance on " + balance.filename + ". Your original is safe.",
            })
            void changed(receipt.frames).catch(() => {})
          }}
        />
      )}
      {open && sid && timeCheck && (
        <CaptureTimeCheck key={sid} sid={sid} close={()=>setTimeRequest(undefined)}/>
      )}
      {open && sid && alternatives && (
        <ShortlistAlternatives key={sid} sid={sid} name={shootName || "Current shoot"} target={alternatives.target} focusSet={alternatives.focusSet} named={alternatives.named}
          verify={()=>book.checkBrief()} close={()=>setCompareRequest(undefined)}
          applied={(result,ids)=>{
            setCompareRequest(undefined)
            scroll.current=true
            append({question:alternatives.question,text:""})
            append({type:"done",text:burstReceipt(result)+". Ratings and edits stayed with each photo.",
              shortlistReceipt:{token:result.undo,sample:ids.slice(0,4),incoming:true}})
            refreshFlags()
            void load().catch(()=>branchIssue("Flags saved. Refresh to see the current shortlist."))
          }}/>
      )}
      {open && sid && shortlist && (
        <ShortlistSheet key={sid} shootId={sid} shootName={shootName || "Current shoot"}
          frames={shortlist.frames} guide={shortlist.guide} initial={shortlist.options} verify={() => book.checkBrief()}
          reload={() => openShortlist(shortlist, true)} close={() => setDeliverySet(undefined)}
          applied={shortlistApplied}/>
      )}
      {open && sid && info && brushReview && (
        <StudioBrushReview key={brushReview.token} plan={brushReview} frames={info.frames}
          verify={() => book.checkBrief()} close={() => setBrushPlan(undefined)}
          applied={(receipt) => {
            setBrushPlan(undefined)
            append({ question: brushReview.question, text: "" })
            lightingApplied(receipt)
          }}
        />
      )}
      {open && sid && info && proofSet && (
        <StudioProofs
          key={proofSet.token}
          sid={sid}
          proof={proofSet}
          scanAll={!!proofReview?.scanAll}
          frames={info.frames}
          verify={proofSet.resume || proofSet.tone ? () => book.checkBrief() : last?.plan?.borrowed || last?.reopened
            ? () => book.checkBrief(last.plan?.borrowed?.layers) : undefined}
          checkpoint={!book.temporary && proofSet.takes?.length && (!book.review || proofSet.resume)
            ? async (draft) => {
                const sources = proofSet.resume ? undefined : last?.plan?.borrowed?.layers
                await book.checkBrief(sources)
                const row = await book.sync()
                if (row.id !== book.current.id || !row.version) throw Error("Save this chat first.")
                const saved = await post<NonNullable<Entry["draft"]>>(sid + "/adjust", {
                  action: "saveReview", token: proofSet.token, chat: row.id, version: row.version,
                  sources: sources ?? [], ...draft,
                })
                book.markReview(saved)
                checkSet(undefined)
                if (!proofSet.resume) append({text:"Your review is saved in this chat. No edits applied."})
              } : undefined}
          close={() => checkSet(undefined)}
          applied={(receipt) => {
            checkSet(undefined)
            if (proofSet.resume) book.markReview()
            scroll.current = true
            append({
              type: "undo",
              checkedSet: true,
              lightReceipt: receipt,
              text:
                "Updated " +
                asCount(receipt.count) +
                ". " +
                ((proofSet.tone?.total ?? proofSet.count) - receipt.count) +
                " left out. No files exported.",
              delivery: !proofSet.resume && !proofSet.tone && last?.plan?.afterExport
                ? {
                    intent: "delivery",
                    delivery: last.plan.afterExport,
                    scope: "group",
                    group: receipt.frames,
                  }
                : undefined,
            })
            void changed(receipt.frames).catch(() => {})
          }}
        />
      )}
      {open && sid && info && moments && (
        <StudioMoments
          sid={sid}
          frames={info.frames}
          rev={rev}
          start={moments}
          close={() => setSearch(undefined)}
          openPhoto={(frame) => {
            setSearch(undefined)
            attach(frame)
            if (wide) setMode("edit")
            requestAnimationFrame(() => input.current?.focus())
          }}
          match={(group, first, changes, instruction) => {
            setSearch(undefined)
            if (wide) setMode("edit")
            queueMatch({
              sid,
              plan: {
                intent: first ? "starter" : "adjust",
                scope: "group",
                group,
                ...(changes
                  ? { changes, query: instruction }
                  : {
                      control: "reference",
                      referenceFrame: moments.frame,
                      strength: 70,
                    }),
                sourceScope:
                  moments.scope === "stars" || moments.scope === "shortlist" ? moments.scope : undefined,
                target: group[0],
              },
            })
          }}
        />
      )}
      {open && lighting && sid === lighting.sid && (lighting.corrections ? (
        <StudioGalleryFixes sid={sid} source={lighting.corrections} verifyFace={verifyFaceEdit}
          close={() => setLighting(undefined)} applied={lightingApplied} />
      ) : lighting.gallery ? (
        <StudioGallery
          sid={sid}
          start={lighting.gallery}
          verifyFace={verifyFaceEdit}
          resume={lighting.resume}
          frames={info?.frames}
          applied={lightingApplied}
          close={(gallery, text) => {
            setLighting(undefined)
            if (last?.gallery) amendPreview(last, { gallery, text:text ?? last.text })
          }}
          attach={(id) => {
            setLighting(undefined)
            if (last?.gallery) amendPreview(last, {gallery: undefined})
            attach(id)
            if (wide) setMode("edit")
          }}
          done={(text, gallery) => {
            setLighting(undefined)
            scroll.current = true
            append({ text, gallery })
          }}
        >
          {(seed) => lightingPanel(lighting, seed)}
        </StudioGallery>
      ) : lightingPanel(lighting))}
      {open && detail && sid === detail.sid && (
        <StudioDetail
          area={detail}
          close={() => setDetail(undefined)}
          onResult={({ source, proof, control, delta, message }) => {
            setDetail(undefined)
            scroll.current = true
            if (detail.token && last?.proof?.token === detail.token) {
              amendPreview(last, { areaNote: message })
              return
            }
            if (detail.frame !== inspectionFrame) return
            if (proof) {
              attach(detail.frame)
              if (wide) setMode("edit")
              append({
                type: "apply",
                proof,
                text: message,
                target: detail.frame,
                plan: { intent: "adjust", scope: "frame", target: detail.frame, control, delta },
                before: {
                  id: detail.frame,
                  url: "data:image/jpeg;base64," + source.image,
                  name: source.filename,
                },
              })
            } else append({ text: message, target: detail.frame })
          }}
        />
      )}
      {open && wide && (
        <StudioStage compareHost={setComparisonHost}
          {...{
            sid,
            mode,
            setMode,
            info,
            story,
            send,
            changed,
            agents,
            updateAgents,
            reviewAgent,
            workflow,
            mark,
            lock,
          }}
          name={shootName}
          frame={active}
          choose={attach}
          refresh={load}
          revision={rev}
          previewFrame={(id) => void changeExample(id)}
          suggestion={
            last?.type === "apply" && last.proof && last.target && last.before
              ? { proof: last.proof, frame: last.target, previous: last.before.url, against: alternate(last.variations), compareSaved: last.variations?.against === 0 }
              : undefined
          }
          busy={!!busy}
          open={follow}
          onApplied={(proof, id, undo) => {
            append({
              text: undo ? "Restored your previous edit." : "Changes saved. Your originals are safe.",
              type: undo ? "done" : "undo",
              target: id,
              proof: undo ? undefined : proof,
              plan: undo ? undefined : { intent: "adjust", changes: proof && changesFor(proof) },
            })
          }}
        />
      )}
      {delivery && sid && sid === delivery.sid && (
        <ExportDialog
          open
          studio={delivery.draft}
          shootId={sid}
          frames={delivery.draft.frames}
          frameIds={delivery.draft.frames.map((f) => f.id)}
          onOpenChange={(value) => {
            if (!value) setDelivery(undefined)
          }}
          onLightroom={() => follow("/shoots/" + sid + "/write")}
          onError={(text) => append({ text })}
          onExported={(_file, n) =>
            append({
              text: n
                ? "Export finished with " + n + " skipped. Check the receipt."
                : "Export finished. Review the saved copies in the receipt.",
            })
          }
        />
      )}
      {layout && info && (
        <StudioLayout
          sid={sid}
          frames={info.frames}
          start={layout.target}
          initialPhotos={layout.group}
          canvas={layout.canvas}
          query={layout.query || ""}
          close={() => setLayout(undefined)}
        />
      )}
      {paint?.target && (
        <FinishCopy
          id={paint.target}
          start={paint.control}
          draft={paint.finishCopy}
          prompt={paint.query}
          close={() => setPaint(undefined)}
        />
      )}
      {expression && (
        <StudioExpression
          sid={sid}
          frame={expression}
          close={() => setExpression(undefined)}
          saved={(r) => {
            setExpression(undefined)
            append({
              text: "Expression saved on a separate copy. Your original is safe.",
              type: "restoreEyes",
              plan: { intent: "point", control: "expression" },
              target: expression.id,
              patch: r.patch_id,
              images: [{ url: "/engine" + r.proof, name: "Expression swap" }],
            })
            refreshFlags()
            void changed([expression.id]).catch((e) => append({ text: messageFor(e) }))
          }}
        />
      )}
      {repair && (
        <GroupRepair
          {...repair}
          shootId={sid}
          busy={!!busy}
          close={() => {
            if (!busy) setRepair(undefined)
          }}
          apply={(c) => void repairEyes(c)}
        />
      )}
      <aside hidden={!open} className="sy-window" role={open ? "dialog" : undefined} aria-label="Studio chat">
        <header>
          <button className="nb-history" disabled={locked} title="Conversations, projects and assistants"
            aria-label="Conversation history" onClick={()=>openShelf()}><History/></button>
          <button className="sy-title nb-title" disabled={locked || book.temporary} title="Chat settings"
            aria-label="Chat settings" onClick={()=>openShelf(true)}>
            <strong><span>{book.temporary ? "Temporary chat" : book.current.title || (book.context.project || book.context.agent ? "New conversation" : "Studio")}</span>{!book.temporary && <ChevronDown/>}</strong>
            <small>{book.temporary ? "History off" : book.context.project?.title || shootName || "Photo assistant"}</small>
          </button>
          <button title="New conversation" aria-label="New conversation" disabled={locked} onClick={reset}>
            <Plus />
          </button>
          <button
            title={wide ? "Compact view" : "Expand chat"}
            aria-label={wide ? "Compact view" : "Expand chat"}
            disabled={draft || stageBusy}
            onClick={() => expand(!wide)}
          >
            {wide ? <Minimize2 /> : <Maximize2 />}
          </button>
          <button
            aria-label="Chat options"
            title="Chat options"
            aria-expanded={menu}
            onClick={() => toggle(!menu)}
          >
            <Ellipsis />
          </button>
          <button aria-label="Minimize chat" title="Minimize" disabled={draft || stageBusy} onClick={close}>
            <Minus />
          </button>
        </header>
        {branchError && <div className="nb-error" role="alert">{branchError}<button onClick={()=>branchIssue("")}>Dismiss</button></div>}
        {book.error && <div className="nb-error" role="alert">Chat not saved. {book.error}
          <button onClick={book.retry}>Retry</button><button onClick={book.fork}>Save a copy</button></div>}
        {book.review && !viewer && !picker && <StudioResume key={book.review.rev} draft={book.review}
          disabled={locked} resume={() => void savedReview()} clear={() => void savedReview(true)}/>}
        {!viewer && !picker && !last?.returning && <ChatLook minimal={lookStart} book={book} shoot={sid} disabled={locked} edit={()=>openShelf(true)} preview={i=>void tryLook(i)}/>}
        {menu && (
          <>
            <button className="sy-cover" aria-label="Close options" onClick={() => toggle(false)} />
            <div className="sy-menu">
              {online && active && <button disabled={locked} aria-pressed={vision} onClick={()=>{see(vision?undefined:visit);toggle(false)}}>
                <ImagePlus/> {vision?"Remove preview":"Include this photo once"}
              </button>}


              <button disabled={locked} onClick={()=>openShelf()}><History/>Chats, projects &amp; assistants</button>
              {!book.temporary && turns.at(-1)?.role === "studio" && <button disabled={locked} onClick={()=>void branch(turns.length)}>Start a new chat from here</button>}
              <label>
                {book.context.level ? "Default editing help" : "Editing help"}
                <select
                  value={defaultLevel}
                  aria-label="Editing help"
                  onChange={(e) => void selectLevel(e.target.value as Level)}
                >
                  {Object.entries(levels).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v[0]}
                    </option>
                  ))}
                </select>
              </label>
              {sid && (
                <button
                  onClick={() =>
                    void send("Export photos", {
                      intent: "delivery",
                      scope: "choose",
                      delivery: { template: "{original}", preset: "print", start: 1 },
                    })
                  }
                >
                  Export copies
                </button>
              )}
              {sid && (
                <button disabled={locked} onClick={() => void send("Gallery review")}>
                  Gallery review
                </button>
              )}
              {sid && (
                <button disabled={locked} onClick={() => void send("Lightroom color check")}>
                  Lightroom color check
                </button>
              )}
              {sid && (
                <button disabled={locked} onClick={() => void send("Lighting check")}>
                  Lighting check
                </button>
              )}
              {sid && active && (
                <button disabled={locked} onClick={() => void send("More like this")}>
                  Find similar photos
                </button>
              )}
              {sid && active && (
                <button onClick={() => void send("Photo history", { intent: "history" })}>
                  Photo history
                </button>
              )}
              {sid && (
                <button onClick={() => void send("Photo layout", { intent: "layout" })}>Photo layout</button>
              )}
              {levelError && <p role="alert">{levelError}</p>}
              {sid && (
                <button onClick={() => void send("My profiles", { intent: "profiles", mode: "list" })}>
                  My profiles
                </button>
              )}
              {sid && (
                <button onClick={() => void send("My saved style", { intent: "taste" })}>
                  My saved style
                </button>
              )}
              {!wide && (
                <>
                  <button
                    onClick={() => {
                      dock(!left)
                      toggle(false)
                    }}
                  >
                    {left ? <PanelRight /> : <PanelLeft />}Move to the {left ? "right" : "left"}
                  </button>
                </>
              )}
              <button onClick={() => tools()}>
                <Layers3 />
                All tools
              </button>
              <button onClick={() => tools({ intent: "agents" })}>
                <CirclePlus />
                External agents
              </button>
              {key === "saved" || key === "session" ? (
                <button
                  disabled={locked || connecting}
                  aria-pressed={online}
                  onClick={() => {
                    void setPlanner(!online)
                  }}
                >
                  <Check style={{ opacity: online ? 1 : 0 }} />
                  Plan questions with OpenAI
                </button>
              ) : (
                <button onClick={() => follow("/settings?section=Providers")}>
                  <ArrowUpRight />
                  Connect OpenAI
                </button>
              )}
              {(key==="saved" || key==="session") && <small className="sy-consent">OpenAI uses this question and up to six previous requests. Text mode is remembered. API rates apply.</small>}
              {providerError && <small role="alert">{providerError}</small>}
            </div>
          </>
        )}
        {viewer && media && (
          <div className="sy-view" tabIndex={0} ref={(node) => node?.focus()}>
            <div>
              <button onClick={() => view(undefined)}>
                <ChevronLeft />
                Chat
              </button>
              <span>
                {viewer.index + 1} of {viewer.items.length}
              </span>
              <button
                aria-label="Previous image"
                disabled={!viewer.index}
                onClick={() => goto(viewer.index - 1)}
              >
                <ChevronLeft />
              </button>
              <button
                aria-label="Next image"
                disabled={viewer.index === viewer.items.length - 1}
                onClick={() => goto(viewer.index + 1)}
              >
                <ChevronRight />
              </button>
            </div>
            <img src={media.url} alt={media.name} />
            <div>
              <div className="sy-title">
                <strong>{media.name}</strong>
                <small>{media.caption}</small>
              </div>
              {media.referenceId && (
                <button
                  className="sy-primary"
                  onClick={() => void matchReference({ referenceId: media.referenceId })}
                >
                  Use this look
                </button>
              )}
              {media.id &&
                media.id !== active?.id &&
                active &&
                !media.proof &&
                info?.frames.some((f) => f.id === media.id && f.edited) && (
                  <button onClick={() => void matchReference({ referenceFrame: media.id })}>
                    Match this look
                  </button>
                )}
              {media.id && (
                <>
                  <button
                    onClick={() => {
                      attach(media.id)
                      if (wide && !media.proof) setMode("edit")
                      view(undefined)
                    }}
                  >
                    Use in chat
                  </button>
                  <button
                    className="sy-primary"
                    onClick={() => follow("/shoots/" + sid + "/edit/" + media.id)}
                  >
                    {media.proof ? "Catalog edit" : "Edit"} <ArrowUpRight />
                  </button>
                </>
              )}
            </div>
          </div>
        )}
        {/* Leave a live audit mounted under the viewer so inspecting a photo cannot reset a veto. */}
        {(!viewer || !media || last?.cullAudit) && (
          <>
            <div
              className="sy-thread"
              ref={list}
              onScroll={(e) => {
                const el = e.currentTarget
                const bottom = el.scrollHeight - el.clientHeight - el.scrollTop < 50
                scroll.current = bottom
                setAway(!bottom)
              }}
            >
              {lookStart && active && (
                <LookStart key={book.current.id} part={openingPart} choose={setOpeningPart} book={book} shoot={sid} disabled={locked} active={active.id}
                  add={()=>file.current?.click()} preview={(i,part)=>{
                    const source=i<0?"my look":"example "+(i+1)
                    const question=part==="all"?(i<0?"Preview ":"Match ")+source:"Match only the "+part+" from "+source
                    void tryLook(i,question,part)
                  }}/>
              )}
              {!lookStart && !messages.length && !past.length && !picker && (
                <div className="sy-start">
                  <h2>
                    {wide && mode !== "edit"
                      ? {
                          story: "Tell the story",
                          finish: "Ready to finish?",
                          card: "Start with a backup",
                          agents: agents?.active && agents.shoot!==sid ? "Connected elsewhere" : agents?.active && agents.shoot===sid
                            ? pending.length ? "What would you change?" : "Your agent is connected"
                            : "Connect your tools",
                          cull: "Find your best photos",
                        }[mode]
                      : active
                        ? level === "guided"
                          ? "How should it feel?"
                          : "What would you change?"
                        : sid
                          ? "Where should we start?"
                          : "What are you working on?"}
                  </h2>
                  {active && level === "guided" && (!wide || mode === "edit") && (
                    <p>
                      Describe what you see, like “It’s too yellow” or “Their faces are too dark.” You’ll see
                      a preview first.
                    </p>
                  )}
                  {sid && (!wide || mode === "edit") && (
                    <button onClick={() => file.current?.click()}>
                      <ImagePlus />
                      Match a photo
                      <ChevronRight />
                    </button>
                  )}
                  {!!active?.edited && (!wide || mode === "edit") && (
                    <button onClick={() => void send("What should I try next?", { intent: "advice" })}>
                      <Sparkles />
                      Suggest an edit
                      <ChevronRight />
                    </button>
                  )}
                  {!!related.length && (!wide || mode === "story") && (
                    <button
                      className="sy-story-lead"
                      onClick={() => void send("Show my story", { intent: "story", count: 40 })}
                    >
                      <span>
                        {related.map((p) => (
                          <img key={p.id} src={p.url} alt="" />
                        ))}
                      </span>
                      <div>
                        <strong>{story?.frames.length} photographs</strong>
                        <small>
                          View story <ChevronRight />
                        </small>
                      </div>
                    </button>
                  )}
                  {chips
                    .filter(([, , p]) => !wide || (mode === "edit" && p.intent === "adjust") || !active)
                    .filter(([, , p]) => !(related.length && p.intent === "story"))
                    .map(([caption, Icon, p]) => (
                      <button key={caption} onClick={() => void send(caption, p)}>
                        <Icon />
                        {caption}
                        <ChevronRight />
                      </button>
                    ))}
                  {active?.edited && active.pick !== -1 && !active.misfire && (!wide || mode === "edit") ? (
                    <button onClick={() => void send("Check white balance")}>
                      <Pipette />
                      Check white balance
                      <ChevronRight />
                    </button>
                  ) : null}
                  {active && (!wide || level === "quiet") && (
                    <button onClick={() => void send("Inspect this photo", { intent: "inspect" })}>
                      <ChartNoAxesColumn />
                      Check light and camera settings
                      <ChevronRight />
                    </button>
                  )}
                  {wide && sid && mode === "story" && (
                    <button onClick={() => void send("Compare nearby frames", { intent: "storyFrame" })}>
                      <Images />
                      Compare this moment
                      <ChevronRight />
                    </button>
                  )}
                  {wide && sid && mode === "cull" && (
                    <>
                      <button onClick={() => void send("How many photos should I keep?")}>
                        <Images />
                        Suggest a shortlist size
                        <ChevronRight />
                      </button>
                      {!!info?.selected && (
                        <>
                          <button onClick={() => void send("Check my cull")}>
                            <ScanEye />
                            What did I miss?
                            <ChevronRight />
                          </button>
                          <button onClick={() => void send("Compare burst alternatives")}>
                            <Layers3 />
                            Compare similar photos
                            <ChevronRight />
                          </button>
                        </>
                      )}
                    </>
                  )}
                  {wide && sid && mode === "finish" && (
                    <button onClick={() => void send("How do I finish in Lightroom?")}>
                      <Images />
                      How do I open these edits?
                      <ChevronRight />
                    </button>
                  )}
                  {wide && sid && mode === "agents" && (
                    <p>{agents?.active && agents.shoot === sid
                      ? pending.length ? "Open a request to see the photos. You can adjust the preview here before applying."
                        : "Ask your other app for an edit. Its suggestions will appear here for review."
                      : agents?.active ? "Your agent is working in another shoot. This view stays where you left it."
                        : "Choose what to share, then copy the setup into your MCP client."}</p>
                  )}
                  {wide && sid && mode === "card" && (
                    <button
                      onClick={() =>
                        void send(
                          "When I insert a card, back up my shoot, cull, edit and make a 40-photo story",
                        )
                      }
                    >
                      <Layers3 />
                      Plan a wedding workflow
                      <ChevronRight />
                    </button>
                  )}
                  {wide && sid && mode === "edit" && (
                    <button onClick={() => void send("Edit part of this photo", { intent: "mask" })}>
                      <SlidersHorizontal />
                      Change part of the photo
                      <ChevronRight />
                    </button>
                  )}
                  {(!wide || !sid) && (
                    <button onClick={() => tools({ intent: "workflow" })}>
                      <CirclePlus />
                      Custom workflows
                      <ChevronRight />
                    </button>
                  )}
                </div>
              )}
              <div role="log" aria-label="Messages" aria-live="polite" aria-relevant="additions">
                <PastTurns revision={rev} resume={saved=>void openSelection(saved)} key={book.current.id} events={past} frames={info?.frames || []} disabled={locked}
                  versions={(turn,through)=>void reopenVersions(turn,through)}
                  branch={book.temporary ? undefined : n=>void branch(n)}
                  pick={id=>{attach(id);if(wide)setMode("edit")}} preview={turn=>repreview(turn)}/>
                {messages.map((b, i) =>
                  b.earlier && wide && b.before && b.proof ? (
                    <details key={i} className="sy-take-earlier">
                      <summary title={b.earlier}>
                        <span>{b.proof.take}</span>
                        <span>{b.earlier}</span>
                        <ChevronRight />
                      </summary>
                      <Pair proposal={b.proof} before={b.before} exact={false} />
                    </details>
                  ) : b.question ? (
                    <div key={i} className="sy-user">
                      {b.question}
                    </div>
                  ) : (
                    <div className="sy-reply" key={i}>
                      {b.text && !b.returning && <p>{b.text}</p>}
                      {b===last && b.plan?.intent==="balance" && b.target===active?.id && <button disabled={locked} onClick={()=>void send("Check white balance",b.plan)}>Check white balance</button>}
                      {b===last && b.toolCall && <div className="sy-tool">
                        {Object.keys(b.toolCall.arguments).length>0 && <pre>{JSON.stringify(b.toolCall.arguments,null,2).replaceAll("0".repeat(24),"Current photo")}</pre>}
                        <small>Runs locally. Review proposed edits in External agents.</small>
                        <button disabled={locked || b.toolCall.frame!==active?.id} onClick={()=>void runDesktopTool(b)}>Run tool on this shoot</button>
                      </div>}
                      {b.toolResult && <details className="sy-tool"><summary>Tool result</summary><pre>{b.toolResult}</pre></details>}
                      {online && b===last && b.type==="apply" && b.before && b.proof &&
                        (b.check?.token===b.proof.token ? <p>OpenAI · {b.check.text}</p> :
                        <button disabled={locked} onClick={()=>void checkProposal(b)}>Compare two small previews with OpenAI</button>)}
                      {b.sceneTurns && <SelectionConversation turns={b.sceneTurns} />}
                      {info && (b.savedLink || (b!==last && selectionFor(b))) ? (
                        <SelectionLink saved={b.savedLink ?? selectionFor(b)!} frames={info.frames}
                          revision={rev} disabled={locked} open={saved=>void openSelection(saved)}/>
                      ):null}
                      {sid && info && b===last && b.cullAudit?.sid===sid && b.cullAudit.chat===book.current.id && (
                        <StudioCullAudit viewRef={auditView} stage={!viewer && wide && mode==="cull" ? comparisonHost : null} request={b.cullAudit} frames={info.frames} disabled={locked}
                          dismiss={()=>append({text:"No flags changed.",shortlistReceipt:b.shortlistReceipt})}
                          inspect={(frames,i)=>full(frames.map(f=>({id:f.id,name:f.filename,url:previewUrl(f.id,"full")})),i)}
                          commit={review=>addFlags(b.cullAudit!,review)} rebuild={ids=>rebuildFlags(b.cullAudit!,ids)} ask={question=>void send(question)}/>
                      )}
                      {sid && b===last && b.cullAudit && b.shortlistReceipt && <div className="sy-choices">
                        <button disabled={locked} onClick={()=>void send("Undo shortlist")}>Undo shortlist</button>
                      </div>}
                      {sid && info && b === last && b.shortlistReceipt && !b.cullAudit && (
                        <>
                          <MediaGrid items={b.shortlistReceipt.sample.flatMap(id=>{
                            const frame = info.frames.find(f=>f.id===id)
                            return frame ? [shot(frame,rev)] : []
                          })} enlarge={full}/>
                          <div className="sy-choices">
                            <button disabled={locked} onClick={()=>void send("Check my cull")}>What did I miss?</button>
                            <button disabled={locked} onClick={()=>void send("Compare burst alternatives")}>Compare alternatives</button>
                            <button disabled={locked} onClick={()=>void send("Undo shortlist")}>Undo shortlist</button>
                          </div>
                        </>
                      )}
                      {sid && info && b === last && b.brushReview && (
                        <div className="sy-choices">
                          <button disabled={locked} onClick={() => void reopenBrush(b.brushReview!)}>
                            Check faces again
                          </button>
                        </div>
                      )}
                      {sid && info && b === last && b.brushed && b.lightReceipt && info.undo?.token === b.lightReceipt.token && (
                        <MediaGrid items={b.lightReceipt.frames.flatMap(id => {
                          const frame = info.frames.find(f => f.id === id)
                          return frame ? [shot(frame, rev)] : []
                        })} enlarge={full} />
                      )}
                      {sid && info && b === last && b.lightReview && !locked && (
                        <StudioTonePreview proof={b.lightReview}
                          compare={() => checkSet({sid, proof:b.lightReview!, chat:book.current.id})}
                          ask={text => void send(text)} />
                      )}
                      {info && b===last && b.returning && (
                        <StudioSavedSelection state={b.returning} book={book} rows={info.frames}
                          revision={rev} shoot={sid} busy={locked}
                          update={returning=>amendPreview(b,{returning})}
                          close={()=>append({text:"Selection closed. No edits applied."})}
                          preview={()=>void previewSelection(b)}/>
                      )}
                      {b.masks && b === last && (
                        <div className="sy-choices">
                          {[
                            ["Brighten people", "subject", 0.5],
                            ["Dim the background", "background", 0.55],
                            ["Soften skin", "skin", 0.32],
                            ["Remove background", "cutout", 0],
                          ].map(([label, control, delta]) => (
                            <button
                              key={label}
                              onClick={() =>
                                void send(String(label), {
                                  intent: delta ? "adjust" : "point",
                                  target: b.target,
                                  control: String(control),
                                  delta: +delta,
                                  scope: "frame",
                                })
                              }
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      )}
                      {b.group && b.plan && b === last && info && (
                        <StudioSelection
                          revision={rev}
                          initial={b.manual}
                          remember={(manual) => amendPreview(b, { manual, reviewError: undefined })}
                          scene={b.scene}
                          change={(scene) => amendPreview(b, { scene, reviewError: undefined })}
                          busy={locked}
                          rows={info.frames}
                          plan={b.plan}
                          source={
                            b.plan.control === "profile" ||
                            b.plan.intent === "delivery" ||
                            (b.plan.reviewSet && b.plan.control !== "reference" && !b.plan.referenceFrame)
                              ? ""
                              : b.plan.image
                                ? "data:image/jpeg;base64," + b.plan.image
                                : referenceUrl(b.plan)
                          }
                          review={(ids) => reviewGroup(b.plan!, ids)}
                        />
                      )}
                      {b.group && b === last && b.reviewError && !b.proof && (
                        <small role="alert">{b.reviewError}</small>
                      )}
                      {b.suggestion?.label && b === last && (
                        <button
                          className="sy-link"
                          onClick={() =>
                            void send(b.suggestion!.label!, {
                              intent: "adjust",
                              control: b.suggestion!.control,
                              delta: b.suggestion!.delta,
                              scope: "frame",
                              target: b.target,
                            })
                          }
                        >
                          Preview · {b.suggestion.label}
                        </button>
                      )}
                      {b.delivery && sid && b === last && (
                        <StudioDelivery
                          sid={sid}
                          plan={b.delivery}
                          frame={b.target}
                          open={(draft) => setDelivery({ sid, draft })}
                          disabled={!!locked}
                        />
                      )}
                      {b.history && (
                        <StudioHistory
                          data={b.history}
                          preview={
                            b === last && active?.id === b.target && !locked
                              ? (plan) =>
                                  void send("Compare before " + plan.name, { ...plan, target: b.target })
                              : undefined
                          }
                        />
                      )}
                      {b.profiles && b === last && (
                        <StudioProfiles
                          card={b.profiles}
                          sid={sid}
                          active={active}
                          locked={locked}
                          send={send}
                        />
                      )}
                      {b.remember && b === last && (
                        <MyStyle sid={sid} send={send} frame={b.target} proof={b.proof} />
                      )}
                      {b.plan?.control === "reference" && b.before && b === last && (
                        <button
                          className="sy-look"
                          aria-label="View reference"
                          title="View reference photo"
                          onClick={() =>
                            full(
                              [
                                {
                                  url: b.plan!.image
                                    ? "data:image/jpeg;base64," + b.plan!.image
                                    : referenceUrl(b.plan!),
                                  name: "Reference photo",
                                },
                              ],
                              0,
                            )
                          }
                        >
                          <img
                            alt=""
                            src={
                              b.plan.image ? "data:image/jpeg;base64," + b.plan.image : referenceUrl(b.plan)
                            }
                          />
                          <span><strong>Reference photo</strong><small>View full size</small></span>
                          <Maximize2/>
                        </button>
                      )}
                      {b.keys && (
                        <dl className="sy-keys">
                          {b.keys.map((k) => (
                            <div key={k.keys + k.bound + k.action}>
                              <dt>
                                {k.action}
                                <small>{k.bound}</small>
                              </dt>
                              <dd>
                                <kbd>{k.keys}</kbd>
                              </dd>
                            </div>
                          ))}
                        </dl>
                      )}
                      {b.gallery && b===last && sid===b.gallery.sid && (
                        <GalleryFindings card={b.gallery} open={view=>revisit(b.gallery!,view)} />
                      )}
                      {b.chart && <Chart data={b.chart} scroll={latest} />}
                      {b.images && b.images.length > 0 && <MediaGrid items={b.images} enlarge={full} />}
                      {b.areaNote && <p className="sy-reading">{b.areaNote}</p>}
                      {b.analysis && (
                        <Histogram
                          data={b.analysis}
                          onView={
                            last === b
                              ? (view) => amendPreview(b, { analysis: { ...b.analysis!, view } })
                              : undefined
                          }
                        />
                      )}
                      {b.analysis && last === b && b.target === active?.id && (
                        <button
                          className="sy-link"
                          disabled={locked}
                          onClick={() => inspectArea({ end: b.analysis?.end ?? "high" }, b)}
                        >
                          Check an area
                        </button>
                      )}
                      {b.proof && b.before && (
                        <>
                          {b !== last ? (
                            <details>
                              <summary>Previous preview</summary>
                              {b.earlier && <small>{b.earlier}</small>}
                              <Pair proposal={b.proof} before={b.before} exact={false} />
                            </details>
                          ) : (
                            (!wide || b.target !== active?.id || mode !== "edit") && (
                              <Pair
                                proposal={b.proof}
                                compareWith={alternate(b.variations)}
                                before={b.before}
                                exact={
                                  level === "quiet" &&
                                  !b.proof.geometry &&
                                  !b.proof.local &&
                                  Object.keys(changesFor(b.proof)).length === 1
                                }
                              />
                            )
                          )}
                          {last === b && b.type === "apply" && canRevise(b.proof, b.plan) && active?.id === b.target && (
                            <StudioTakes proof={b.proof} view={b.variations} disabled={locked}
                              expert={level === "quiet"} revise={r => void revisePreview(b, r)} />
                          )}
                          {last === b && b.proof.samples && b.proof.samples.length > 1 && (
                            <div
                              className="sy-examples"
                              data-mirrored={wide && mode === "edit" && b.type === "apply" && b.target === active?.id &&
                                b.proof.frames.length <= 17 && b.proof.samples.every(id => b.proof?.frames.includes(id))}
                              role="group"
                              aria-label="Compare edits across photos"
                            >
                              <div>
                                <strong>Check the look</strong>
                                <button
                                  type="button"
                                  className="sy-link"
                                  disabled={locked || !!b.refine}
                                  onClick={() => {
                                    if (sid && b.proof) checkSet({ sid, proof: b.proof })
                                  }}
                                >
                                  Review {b.proof.count} previews <ChevronRight size={13} />
                                </button>
                              </div>
                              <div>
                                {b.proof.samples.map((id) => {
                                  const row = info?.frames.find((f) => f.id === id)
                                  return (
                                    row && (
                                      <button
                                        key={id}
                                        type="button"
                                        disabled={locked}
                                        aria-label={"Preview on " + row.filename}
                                        aria-pressed={b.target === id}
                                        onClick={() => void changeExample(id)}
                                      >
                                        <img src={previewUrl(id)} alt="" />
                                      </button>
                                    )
                                  )
                                })}
                              </div>
                            </div>
                          )}
                          {last === b && b.plan?.perPhoto && !!Object.keys(b.plan.perPhoto).length && (
                            <details className="sy-summary">
                              <summary>Fine-tuned separately · {Object.keys(b.plan.perPhoto).length}</summary>
                              {Object.entries(b.plan.perPhoto).map(([id, items]) => (
                                <span key={id}>
                                  {info?.frames.find((f) => f.id === id)?.filename} ·{" "}
                                  {Object.entries(items)
                                    .map(([k, v]) => preference(k, v, true))
                                    .join(" · ")}
                                </span>
                              ))}
                            </details>
                          )}
                          {last === b && b.refine && (
                            <div
                              role="group"
                              aria-label="Choose where to apply this adjustment"
                              className="sy-refine"
                            >
                              <strong>
                                {Object.entries(b.refine.moves)
                                  .map(([key, v]) => preference(key, v, level === "quiet"))
                                  .join(" · ")}
                              </strong>
                              <div className="sy-choices">
                                <button
                                  disabled={locked}
                                  onClick={() => void refineProfile(b, b.refine!, true)}
                                >
                                  Just this one
                                </button>
                                <button
                                  disabled={locked}
                                  onClick={() => void refineProfile(b, b.refine!, false)}
                                >
                                  All {asCount(b.proof.count)}
                                </button>
                                <button
                                  disabled={locked}
                                  onClick={() => amendPreview(b, { refine: undefined })}
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          )}
                          {last === b && b.reviewError && <small role="alert">{b.reviewError}</small>}
                          {last === b && b.histogram && (
                            <div aria-label="Proposed histogram" role="region">
                              <strong>Proposed edit · {b.histogram.filename}</strong>
                              <Histogram
                                data={b.histogram}
                                onView={(view) => amendPreview(b, { histogram: { ...b.histogram!, view } })}
                                close={() => amendPreview(b, { histogram: undefined })}
                              />
                              <button
                                className="sy-link"
                                disabled={locked}
                                onClick={() => inspectArea({ end: b.histogram?.end ?? "high" })}
                              >
                                Check an area
                              </button>
                            </div>
                          )}
                          {last === b && b.plan && (b.plan.control==="profile" || b.plan.control==="reference") &&
                            <MatchParts plan={b.plan} proof={b.proof} disabled={locked || active?.id!==b.target}
                              held={book.context.preserve} choose={(part,label)=>void send(label,{...b.plan!,target:b.target,matchPart:part})}/>}
                          {last === b && b.proof.preserve?.length && b.plan?.control!=="profile" && b.plan?.control!=="reference" ?
                            <small>Kept unchanged · {heldNames(b.proof.preserve)}</small> : null}
                          {b.plan?.control === "profile" && last === b && (
                            <div className="sy-strength" role="group" aria-label="Profile strength">
                              {Array.from(new Set([50, 75, 100, b.plan.strength || 100]))
                                .sort((a, c) => a - c)
                                .map((n) => (
                                  <button
                                    key={n}
                                    disabled={locked}
                                    aria-pressed={b.plan?.strength === n}
                                    onClick={() =>
                                      void send("Try " + n + "%", {
                                        ...b.plan!,
                                        strength: n,
                                        target: b.target,
                                      })
                                    }
                                  >
                                    {n}%
                                  </button>
                                ))}
                            </div>
                          )}
                          {b.plan?.control === "reference" && last === b && (
                            <div className="sy-strength" role="group" aria-label="Match strength">
                              {(
                                [
                                  ["Subtle", 35],
                                  ["Balanced", 70],
                                  ["Strong", 100],
                                ] as const
                              ).map(([l, n]) => (
                                <button
                                  key={l}
                                  disabled={locked}
                                  aria-pressed={b.plan?.strength === n}
                                  onClick={() =>
                                    void send(l + " match", { ...b.plan!, strength: n, target: b.target })
                                  }
                                >
                                  {l}
                                </button>
                              ))}
                            </div>
                          )}
                          {!wide && !(active?.id === b.target && canRevise(b.proof, b.plan)) && <small>{b.before.name}</small>}
                          {b === last && !canRevise(b.proof, b.plan) && b.proof.proposed && Object.keys(changesFor(b.proof)).length > 1 && (
                            <details className="sy-summary">
                              <summary>What changed</summary>
                              {Object.entries(changesFor(b.proof)).map(([key, n]) => (
                                <span key={key}>
                                  {level !== "quiet" && preference(key, n) + " · "}
                                  {preference(key, n, true)}
                                </span>
                              ))}
                            </details>
                          )}
                          {b.proof.references && (
                            <MediaGrid
                              items={b.proof.references.map((id, n) => ({
                                name: "Reference " + (n + 1),
                                url: refUrl(id),
                              }))}
                              enlarge={full}
                            />
                          )}
                        </>
                      )}
                      {b.recipe && (
                        <button className="sy-link" onClick={() => tools(b.recipe, b.target)}>
                          {
                            (
                              {
                                story: "Review story",
                                looks: "Manage Look Library",
                                agents: "Connect an agent",
                                workflow: "Review workflow",
                              } as Record<string, string>
                            )[b.recipe.intent]
                          }
                          <ArrowUpRight />
                        </button>
                      )}
                      {b.link && (
                        <button className="sy-link" onClick={() => follow(b.link![1], b.fileSelection)}>
                          {b.link[0]}
                          <ArrowUpRight />
                        </button>
                      )}
                      {((b === last && b.type !== "undo") ||
                        (b.type === "undo" &&
                          info?.undo?.token &&
                          info.undo.token === (b.lightReceipt?.token ?? b.proof?.token))) &&
                        !locked &&
                        b.type &&
                        b.type !== "done" && (
                          <div className="sy-choices" data-variation={b === last && b.type === "apply" && b.target === active?.id && (canRevise(b.proof, b.plan) || b.plan?.control==="profile" || b.plan?.control==="reference")}>
                            {b.type === "retry" ? (
                              <button
                                onClick={() => {
                                  compose(b.prompt || "")
                                  input.current?.focus()
                                }}
                              >
                                Edit question
                              </button>
                            ) : (
                              <>
                                <button
                                  className="sy-primary"
                                  disabled={
                                    locked || !!b.refine || (b.type === "apply" && active?.id !== b.target)
                                  }
                                  onClick={() => void perform(b)}
                                >
                                  {b.type === "undo" ? (
                                    <>
                                      <Undo2 />
                                      Undo
                                    </>
                                  ) : b.type === "batch" ? (
                                    (b.plan?.intent === "finish"
                                      ? "Save settings for "
                                      : b.plan?.intent === "starter"
                                        ? b.plan.starterReceipt ? "Apply first edits to " : "Edit "
                                        : "Cull ") + asCount(b.batch!.eligible)
                                  ) : b.type === "point" ? (
                                    "Open again"
                                  ) : b.type === "restoreEyes" ? (
                                    b.plan?.control === "expression" ? (
                                      "Undo expression swap"
                                    ) : (
                                      "Undo eye repair"
                                    )
                                  ) : b.type === "swap" ? (
                                    "Replace in story"
                                  ) : b.type === "build" ? (
                                    "Build story"
                                  ) : b.type === "edit" ? (
                                    "Start local edit"
                                  ) : b.plan?.control === "history" ? (
                                    "Restore this version"
                                  ) : (
                                    "Apply to " + asCount(b.proof!.count)
                                  )}
                                </button>
                                {b === last && b.brushed && info?.undo?.brushFrames?.length &&
                                  info.undo.token === b.lightReceipt?.token && (
                                  <>
                                    <button disabled={locked} onClick={() => void send(b.softened ? "Soften the last face brush" : "Less light on the faces")}>
                                      {b.softened ? "Softer adjustment" : "Less light"}
                                    </button>
                                    <button disabled={locked} onClick={() => void send("Half as much light on the faces")}>
                                      About half
                                    </button>
                                  </>
                                )}
                                {b === last && b.type === "apply" && b.target !== active?.id && (
                                  <button
                                    onClick={() => {
                                      attach(b.target)
                                      setMode("edit")
                                    }}
                                  >
                                    Return to {b.before?.name}
                                  </button>
                                )}
                                {b === last &&
                                  b.type === "apply" &&
                                  active?.id === b.target &&
                                  b.proof &&
                                  !b.proof.geometry &&
                                  !b.proof.restored && (
                                    <button
                                      disabled={locked || !!b.refine}
                                      title="Check this edit"
                                      onClick={() => void send("Check this edit")}
                                    >
                                      <ScanEye/>
                                      <span>Check this edit</span>
                                    </button>
                                  )}
                                {b === last && canFollow && (
                                  <button title="A little less" onClick={() => void send("A little less")}>
                                    <CircleGauge/>
                                    <span>A little less</span>
                                  </button>
                                )}
                                {b === last &&
                                  (b.type === "apply" || b.type === "undo") &&
                                  b.proof?.proposed &&
                                  active?.id === b.target && (
                                    <button
                                      onClick={() =>
                                        void send("Save as profile", { intent: "profiles", mode: "create" })
                                      }
                                      title="Save as profile"
                                    >
                                      <BookmarkPlus/>
                                      <span>Save as profile</span>
                                    </button>
                                  )}
                                {b === last && assistantSeed() && (
                                  <button
                                    type="button"
                                    disabled={locked}
                                    title="Create assistant from edit"
                                    aria-label="Create assistant from edit"
                                    onClick={() => openAssistant()}
                                  >
                                    <UserRoundPlus/>
                                    <span>Create assistant</span>
                                  </button>
                                )}
                                {b.type !== "undo" && (
                                  <button onClick={() => append({ text: "Discarded. Nothing was applied." })}>
                                    Dismiss
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                        )}
                      {b.type === "undo" &&
                        b === last &&
                        b.proof?.token === info?.undo?.token &&
                        b.target && (
                          <div className="sy-next">
                            {level !== "quiet" && active?.id === b.target && (
                              <Consider
                                sid={sid}
                                frame={b.target}
                                send={send}
                                level={level}
                                disabled={locked}
                              />
                            )}
                            {offer && level !== "quiet" && info && info.total > (b.proof?.count || 0) && (
                              <div className="sy-consider">
                                <strong>Apply this style to the rest of your photos?</strong>
                                <small>Check another photo first. Nothing changes until you approve.</small>
                                <button className="sy-link" disabled={locked} onClick={() => extend("shoot")}>
                                  Preview across the set
                                </button>
                              </div>
                            )}
                            {b.proof?.proposed && (
                              <button
                                className="sy-link"
                                onClick={() => void send("Remember this change", { intent: "taste" })}
                              >
                                Remember a change
                              </button>
                            )}
                          </div>
                        )}
                    </div>
                  ),
                )}
              </div>
              {busy && (
                <div role="status" className="sy-wait">
                  <Sparkles />
                  {busy}…
                  {searching && <button className="sy-link" onClick={() => searching.abort()}>Stop search</button>}
                </div>
              )}
              {(!wide || mode !== "agents") && <AgentQueue compact items={pending} busy={!!locked}
                folded={!!last?.group || last?.type === "apply"}
                review={(p) => void reviewAgent(p)}
                dismiss={(p) => {
                  void post<Session>("agents", { action: "dismiss", id: p.id })
                    .then(updateAgents)
                    .catch((e) => append({ text: messageFor(e) }))
                }} />}
            </div>
            {away && !picker && (
              <button className="sy-jump" aria-label="Jump to latest" onClick={latest}>
                <ArrowDown />
              </button>
            )}
            {picker && (
              <div className="sy-browser">
                <div>
                  <input
                    autoFocus
                    placeholder={last?.returning ? "Choose an edited reference photo" : "Find a file in this shoot"}
                    aria-label={last?.returning ? "Find a reference photo" : "Find a photo"}
                    value={filter}
                    onChange={(e) => search(e.target.value)}
                  />
                  <button aria-label="Close picker" onClick={() => browse(false)}>
                    <X />
                  </button>
                </div>
                <div>
                  {options.map((f) => (
                    <button
                      key={f.id}
                      onClick={() => {
                        if (last?.returning) void matchReference({referenceFrame:f.id})
                        else {
                          attach(f.id)
                          if (wide) setMode("edit")
                        }
                        browse(false)
                        search("")
                      }}
                    >
                      <img src={last?.returning ? renderUrl(f.id,"after",rev) : previewUrl(f.id)} loading="lazy" alt="" />
                      <small>{f.filename}</small>
                    </button>
                  ))}
                </div>
                <small>
                  {options.length
                    ? "Showing " + asCount(options.length) + " · Search by filename to narrow results"
                    : "No photos found"}
                </small>
              </div>
            )}
            <footer>
              <input
                hidden
                type="file"
                ref={file}
                aria-label="Choose reference photo"
                accept="image/jpeg,image/png,image/webp"
                onChange={(e) => {
                  const next = e.target.files?.[0]
                  e.target.value = ""
                  if (next) void matchPhoto(next)
                }}
              />
              {draft && <small>Apply or reset your sliders to continue in chat.</small>}
              {refPhoto && !last?.returning && last?.plan?.control !== "reference" && last?.plan?.control !== "profile" && (
                <div className="sy-ref">
                  <button disabled={locked || !active} onClick={() => void send("Match this look", refPhoto)}>
                    <img
                      alt="Your reference"
                      src={
                        refPhoto.image ? "data:image/jpeg;base64," + refPhoto.image : referenceUrl(refPhoto)
                      }
                    />
                    Match this look
                  </button>
                  <button aria-label="Remove reference" onClick={() => setReference(undefined)}>
                    <X />
                  </button>
                </div>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  submitDraft(input.current?.value ?? prompt)
                }}
              >
                {context && !wide && !last?.returning && (
                  <div className="sy-context">
                    <button onClick={() => full([context], 0)} type="button">
                      <img src={context.url} alt="" />
                      {context.name}
                    </button>
                    <button
                      type="button"
                      disabled={draft}
                      aria-label={wide ? "Change photo" : "Detach photo"}
                      onClick={() => (wide ? browse(true) : attach(""))}
                    >
                      <X />
                    </button>
                  </div>
                )}
                <textarea
                  disabled={!!shelf}
                  ref={input}
                  placeholder={
                    last?.returning ? "Describe a change to these photos…" : messages.length || past.length
                      ? "Ask a follow-up…"
                      : active
                        ? "Describe what you’d like…"
                        : "Ask Studio…"
                  }
                  aria-label="Message Studio"
                  rows={1}
                  maxLength={600}
                  defaultValue={prompt}
                  onInput={(e) => {
                    showUnsent(false)
                    rememberDraft(e.currentTarget.value)
                  }}
                  onKeyDown={(e) => {
                    // Enter can be part of choosing an input method candidate.
                    if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return
                    const visibleDraft = e.currentTarget.value
                    if (e.key === "ArrowUp" && !visibleDraft && !e.shiftKey) {
                      e.preventDefault()
                      compose(retryText)
                    }
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault()
                      if (!e.repeat) submitDraft(visibleDraft)
                    }
                  }}
                />
                <div className="sy-controls">
                  {sid && (
                    <button
                      type="button"
                      disabled={locked}
                      aria-label={last?.returning ? "Choose a reference from this shoot" : "Attach from shoot"}
                      title={last?.returning ? "Choose a reference from this shoot" : "Attach from shoot"}
                      aria-expanded={picker}
                      onClick={() => browse(!picker)}
                    >
                      <Plus />
                    </button>
                  )}
                  {sid && (
                    <button
                      type="button"
                      aria-label="Add a reference photo"
                      title="Match a photo · Choose, paste or drop"
                      disabled={locked}
                      onClick={() => file.current?.click()}
                    >
                      <ImagePlus />
                    </button>
                  )}
                  {sid && !picker && last?.type !== "apply" && (!!active?.edited || last?.returning || last?.group) && (
                    <button
                      type="button"
                      aria-label="Use a saved look"
                      title="Use a look from another chat, project or assistant"
                      className="sy-source-button"
                      disabled={locked || !!(last?.group && !selectionFor(last))}
                      onClick={() => openLooks({ query: "", part: "all" })}
                    >
                      <Layers3 />
                      <span>Looks</span>
                    </button>
                  )}
                  <button type="button" aria-label="Assistant options" onClick={() => toggle(!menu)}>
                    {online ? vision ? "OpenAI · photo" : "OpenAI · text only" : "On this Mac"}
                  </button>
                  <button
                    className="sy-primary"
                    aria-label={online ? vision ? "Send with small preview to OpenAI" : "Send text to OpenAI" : "Send message"}
                    disabled={locked || !prompt.trim()}
                  >
                    <ArrowUp />
                  </button>
                </div>
              </form>
              {unsent && <small role="status">
                {locked ? "Message not sent. Studio is still busy." : "Draft ready. Press Return to send."}
              </small>}
              {online && <small>{vision ? "OpenAI · Includes a 640 px preview for this request." : "OpenAI · Recent questions only. Photos stay local."}</small>}
            </footer>
          </>
        )}
      </aside>
      {drop && <div className="sy-drop">Drop a finished photo to match its look</div>}
    </div>
  )
}
