import { useEffect, useRef, useState } from "react"
import { SlidersHorizontal } from "lucide-react"
import { api, type Frame } from "../lib/api.ts"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { checkKeep, keepLabel, type MustKeep } from "../lib/shortlistKeep.ts"
import { ShortlistReview, type Shortlist } from "./ShortlistReview.tsx"

function quantity(n: number, noun: string) {
  return n + " " + noun + (n === 1 ? "" : "s")
}

type SizeValue = { count: number; percent: boolean }

function resolveSize(value: SizeValue, total: number) {
  const { count, percent } = value
  return {
    target: percent ? Math.max(1, Math.round((total * count) / 100)) : count,
    validTarget: total > 0 && Number.isInteger(count) && count > 0 && count <= (percent ? 100 : total),
  }
}

function SizeField({
  value,
  setValue,
  total,
  exact,
}: {
  value: SizeValue
  setValue: (value: SizeValue) => void
  total: number
  exact: boolean
}) {
  const exactMode = value.percent ? "percent" : "number"
  const exactValue = value.count
  const { target, validTarget } = resolveSize(value, total)
  return (
    <>
      {" "}
      <label htmlFor="shortlist-count">{exact ? "Keep" : "Keep up to"}</label>
      <div className="short-amount">
        <input
          id="shortlist-count"
          data-testid="exact-keep"
          className="num"
          type="number"
          inputMode="numeric"
          min={1}
          max={exactMode === "percent" ? 100 : total}
          placeholder="—"
          value={exactValue || ""}
          onFocus={(e) => e.currentTarget.select()}
          aria-describedby="target-equivalent"
          onChange={(e) => setValue({ ...value, count: Number(e.target.value) })}
        />
        <select
          aria-label="Target unit"
          value={exactMode}
          onChange={(e) => {
            const percent = e.target.value === "percent"
            setValue({
              percent,
              count: !validTarget ? 0 : percent ? Math.max(1, Math.round((target * 100) / total)) : target,
            })
          }}
        >
          <option value="number">Photos</option>
          <option value="percent">Percent</option>
        </select>
      </div>
      <div className="short-equivalent" id="target-equivalent">
        {validTarget
          ? exactMode === "percent"
            ? quantity(target, "photo") + " of " + total.toLocaleString()
            : (target / total).toLocaleString(undefined, {
                style: "percent",
                maximumFractionDigits: 1,
              }) + " of this shoot"
          : "Choose a size"}
      </div>
    </>
  )
}

export function PlanFirstCull({
  total,
  shootName,
  close,
  start,
}: {
  total: number
  shootName: string
  close: () => void
  start: (value?: SizeValue) => void
}) {
  const [value, setValue] = useState<SizeValue>({ count: 0, percent: false })
  const { validTarget } = resolveSize(value, total)
  return (
    <Modal
      open
      title="Set a shortlist size"
      focusTitle
      testId="first-cull-target"
      onKeyDown={(e) => e.stopPropagation()}
      onOpenChange={(open) => {
        if (!open) close()
      }}
      footer={
        <div className="short-footer">
          <Button onClick={close}>Cancel</Button>
          <Button
            variant="primary"
            disabled={!!value.count && !validTarget}
            onClick={() => start(validTarget ? value : undefined)}
          >
            Run cull and review
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        <p className="short-scope">
          <strong>{shootName}</strong>Entire shoot · {quantity(total, "photo")}
        </p>
        <p className="short-note">Culling · Beta — Review the suggestions. Originals stay available.</p>
        <div className="short-target">
          <SizeField value={value} setValue={setValue} total={total} exact />
          {value.count !== 0 && !validTarget && (
            <p className="short-note" role="alert">
              Enter a whole number from 1 to {value.percent ? 100 : total}.
            </p>
          )}
        </div>
        <p>Leave the size blank for a suggestion based on the bursts in this shoot.</p>
        <p className="short-note">
          The cull scores and flags the entire shoot, including hidden photos. Manual decisions stay
          protected. You’ll review the target before applying it.
        </p>
      </div>
    </Modal>
  )
}

export type TargetGuide = {
  suggested: number | null
  additionalBursts: number
  protected: number
  maximum: number
  unscored: number
  ungrouped: number
}
export type ShortlistRequest = {
  suggested?: boolean
  count: number
  agentRevision?: string
  mustKeep?: MustKeep
  exact: boolean
  avoidBlinks: boolean
  percent?: boolean
  story?: boolean
  wedding?: boolean
  personal?: boolean
  spread?: boolean
}
export type ShortlistResult = Shortlist & { undo?: string | null }
export function ShortlistSheet({
  shootId,
  shootName,
  frames,
  initial,
  guide,
  blocked,
  busy,
  verify,
  reload,
  close,
  applied,
  undoShortlist,
  remember,
}: {
  shootId: string
  shootName: string
  frames: Frame[]
  guide?: TargetGuide
  initial: ShortlistRequest
  blocked?: boolean
  busy?: (value: boolean) => void
  verify?: () => Promise<unknown>
  reload: () => Promise<unknown>
  close: () => void
  applied: (result: ShortlistResult) => void
  undoShortlist?: () => Promise<void>
  remember?: (value: { exact: boolean; avoidBlinks: boolean; spread: boolean }) => void
}) {
  const total = frames.length
  const flagged = frames.filter((f) => f.pick === 1).length
  const submitting = useRef(false)
  const [agentReady, setAgentReady] = useState(!initial.agentRevision)
  const initialReview = useRef(initial.agentRevision)
  const [applying, setApplying] = useState(false)
  const [attempt, retry] = useState(0)
  const [size, setSize] = useState<SizeValue>({
    count: initial.suggested ? (guide?.suggested ?? 0) : initial.count,
    percent: initial.percent ?? false,
  })
  const shortlistEscape = useRef<(() => boolean) | null>(null)
  const [overrides, setOverrides] = useState<Record<string, "pin" | "exclude">>({})
  const pinned = Object.keys(overrides).filter((id) => overrides[id] === "pin")
  const excluded = Object.keys(overrides).filter((id) => overrides[id] === "exclude")
  const [mustKeep, requirePhotos] = useState(initial.mustKeep)
  const [optionsOpen, showOptions] = useState(!!initial.suggested)
  const optionButton = useRef<HTMLButtonElement>(null)
  const [inspectKeep, inspectPhotos] = useState(false)
  const [avoidBlinks, setAvoidBlinks] = useState(initial.avoidBlinks)
  const [method, setMethod] = useState(
    initial.story ? "Story" : initial.spread ? "Timeline" : initial.exact ? "Exact count" : "Variety",
  )
  const exact = method !== "Variety"
  const spread = method === "Timeline"
  const story = method === "Story"
  const [weddingMode, setWeddingMode] = useState(!!initial.wedding)
  const [personalMode, setPersonalMode] = useState(!!initial.personal)
  const personal = spread && personalMode
  const wedding = story && weddingMode
  const [progress, setProgress] = useState("")
  const [preview, setPreview] = useState<{
    key: string
    source: Frame[] | null
    plan?: Shortlist
    error?: string
  } | null>(null)
  const { target, validTarget } = resolveSize(size, total)
  const targetPath = `/shoots/${shootId}/select-top`
  const key = JSON.stringify({
    n: target,
    exact,
    spread,
    ...(personal ? { personal: true } : {}),
    ...(wedding ? { story: true, wedding: true } : story ? { story: true } : {}),
    avoid_blinks: avoidBlinks,
    pinned,
    excluded,
    must_keep: mustKeep,
    preview: true,
  })
  const currentPlan = preview?.key === key && preview.source === frames ? preview : null
  const plan = currentPlan?.plan
  const exactNote = currentPlan?.error
  const other =
    exact &&
    plan?.same_count?.selected === target &&
    plan.same_count.method === (spread ? "score" : "timeline")
      ? plan.same_count
      : null
  const alternative = spread ? "Exact count" : "Timeline"
  const [inspectDifferences, inspect] = useState(false)
  const comparing = !!(inspectDifferences && other?.replaced && plan?.differences)
  const selections = new Set(plan?.selected_ids)
  const outside = plan?.five_star_ids?.filter((id) => !selections.has(id)) ?? []
  const impact = plan?.must_keep
  const checking = inspectKeep && !comparing && (!!impact || outside.length > 0)
  const reviewButton = useRef<HTMLButtonElement>(null)
  const focusedReview = checking || comparing
  function backToPlan() {
    inspectPhotos(false)
    requestAnimationFrame(() => reviewButton.current?.focus())
  }
  function selectMethod(next: string) {
    inspectPhotos(false)
    inspect(false)
    setMethod(next)
  }

  useEffect(() => {
    if (!validTarget) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      async function prepare() {
        if (!story) return
        setProgress("Reading local previews…")
        while (!controller.signal.aborted) {
          const status = await api<{ status: string; checked: number; total: number }>(
            `/shoots/${shootId}/story-cull${wedding ? "?wedding=true" : ""}`, { method: "POST", signal: controller.signal },
          )
          if (controller.signal.aborted) return
          if (status.status === "ready") {
            setProgress("")
            return
          }
          if (status.status !== "running") throw Error("Story analysis stopped. Try again.")
          setProgress(`${wedding ? "Finding wedding moments" : "Reading subjects"} · ${status.checked} of ${status.total}`)
          await new Promise((resolve) => window.setTimeout(resolve, 1200))
        }
      }
      void prepare().then(() => api<Shortlist>(targetPath, {
        method: "POST",
        signal: controller.signal,
        body: key,
      }))
        .then((result) => {
          if (controller.signal.aborted) return
          if (initialReview.current && initialReview.current !== result.revision)
            throw Error("The shoot changed. Close this review and ask your agent to preview it again.")
          if (
            !result.revision ||
            personal !== !!result.personal || story !== !!result.story || wedding !== !!result.wedding ||
            !Array.isArray(result.selected_ids) ||
            !Array.isArray(result.available_ids) ||
            (spread && (!result.spread || !result.timeline)) ||
            (!spread && result.spread)
          )
            throw new Error("Restart Studio—Y Photo to update the culling engine.")
          const ids = new Set(frames.map((f) => f.id))
          const previous = new Set(frames.filter((f) => f.pick === 1).map((f) => f.id))
          if (
            (result.frame_count !== undefined && result.frame_count !== frames.length) ||
            (result.previous_ids &&
              (previous.size !== result.previous_ids.length ||
                result.previous_ids.some((id) => !previous.has(id))))
          )
            throw Error("The shoot or flags changed. Refresh before choosing.")
          if (
            result.selected_ids.length !== result.selected ||
            new Set(result.selected_ids).size !== result.selected ||
            result.selected_ids.some((id) => !ids.has(id)) ||
            result.selected > target ||
            (exact && result.selected !== target)
          )
            throw Error("The proposed photos changed. Refresh before choosing.")
          checkKeep(mustKeep, result, ids)
          const proposal = new Set(result.selected_ids)
          const overrides = JSON.parse(key) as { pinned: string[]; excluded: string[] }
          if (
            overrides.pinned.some((id) => !proposal.has(id)) ||
            overrides.excluded.some((id) => proposal.has(id))
          ) {
            throw Error("Couldn’t verify individual changes. Refresh the shortlist.")
          }
          if (result.differences) {
            const { score_only, timeline_only, warning_ids, uncertain_ids } = result.differences
            const selected = new Set(result.selected_ids)
            const changed = new Set([...score_only, ...timeline_only])
            if (
              !exact ||
              !result.same_count ||
              result.same_count.selected !== target ||
              result.same_count.method !== (spread ? "score" : "timeline") ||
              result.same_count.replaced !== score_only.length ||
              timeline_only.length !== score_only.length ||
              changed.size !== 2 * score_only.length ||
              score_only.some((id) => !ids.has(id) || selected.has(id) === spread) ||
              timeline_only.some((id) => !ids.has(id) || selected.has(id) !== spread) ||
              warning_ids.some((id) => !changed.has(id)) ||
              uncertain_ids.some((id) => !changed.has(id)) ||
              result.locked_ids.some((id) => changed.has(id))
            )
              throw Error("The comparison changed. Refresh before choosing.")
          }
          initialReview.current = undefined
          setAgentReady(true)
          setPreview({ key, source: frames, plan: result })
        })
        .catch((err) => {
          if (!controller.signal.aborted)
            setPreview({
              key,
              source: frames,
              error: err instanceof Error ? err.message : "Preview unavailable",
            })
        })
    }, 200)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [targetPath, key, validTarget, frames, attempt, exact, target, spread, mustKeep, story, wedding, personal, shootId])

  useEffect(() => {
    if (!story) remember?.({ exact, avoidBlinks, spread })
  }, [remember, exact, avoidBlinks, spread, story])
  async function refresh() {
    setPreview(null)
    try {
      await reload()
      retry((n) => n + 1)
    } catch {
      setPreview({ key, source: frames, error: "Couldn’t refresh photos." })
    }
  }
  async function applyTarget() {
    if (
      checking ||
      comparing ||
      !plan?.selected ||
      submitting.current ||
      blocked ||
      !validTarget ||
      exactNote
    )
      return
    submitting.current = true
    setApplying(true)
    busy?.(true)
    try {
      await verify?.()
      const result = await api<ShortlistResult>(targetPath, {
        method: "POST",
        body: JSON.stringify({
          n: target,
          exact,
          spread,
          ...(personal ? { personal: true } : {}),
          ...(wedding ? { story: true, wedding: true } : story ? { story: true } : {}),
          avoid_blinks: avoidBlinks,
          pinned,
          excluded,
          must_keep: mustKeep,
          revision: plan.revision,
        }),
      })
      if (
        result.revision !== plan.revision ||
        result.selected !== plan.selected ||
        result.selected_ids?.length !== plan.selected ||
        result.selected_ids.some((id, i) => id !== plan.selected_ids[i])
      )
        throw Error("Check the saved flags before trying again. The response didn’t match your preview.")
      applied(result)
    } catch (err) {
      setPreview({ key, source: frames, error: err instanceof Error ? err.message : "Selection failed" })
    } finally {
      submitting.current = false
      setApplying(false)
      busy?.(false)
    }
  }
  return (
    <Modal
      xl
      open
      onKeyDown={(event) => event.stopPropagation()}
      onOpenChange={(open) => {
        if (!open && !submitting.current) close()
      }}
      title="Shortlist"
      testId="cull-targets-sheet"
      onEscapeKeyDown={(event) => {
        if (shortlistEscape.current?.()) event.preventDefault()
        else if (checking) {
          event.preventDefault()
          backToPlan()
        } else if (comparing) {
          event.preventDefault()
          inspect(false)
          requestAnimationFrame(() => optionButton.current?.focus())
        }
      }}
      focusTitle
      footer={
        <div hidden={focusedReview}>
          <div className="short-confirm">
            <div className="short-result" data-testid="cull-target-result" role="status">
              {!validTarget
                ? "Enter a whole number from 1 to " + (size.percent ? 100 : total) + "."
                : exactNote ||
                  (plan ? (
                    <>
                      <strong>
                        {flagged === plan.selected
                          ? plan.added
                            ? plan.added + " in · " + plan.removed + " out"
                            : "Flags unchanged"
                          : flagged + " → " + quantity(plan.selected, "flagged photo")}
                      </strong>
                      <span>Other scored photos will be rejected. Locked decisions stay.</span>
                    </>
                  ) : (
                    (story && progress) || "Checking the selection…"
                  ))}
            </div>
            <div className="short-footer">
              <Button disabled={applying} onClick={() => close()}>
                Cancel
              </Button>
              <Button
                variant="primary"
                disabled={
                  checking ||
                  comparing ||
                  applying ||
                  blocked ||
                  !plan ||
                  !validTarget ||
                  !!exactNote ||
                  !plan.selected
                }
                data-testid="apply-exact"
                onKeyDown={(event) => {
                  if (event.repeat) event.preventDefault()
                }}
                onClick={(event) => { if (event.detail < 2) void applyTarget() }}
              >
                {applying ? "Applying…" : plan ? `Keep ${quantity(plan.selected, "photo")}` : "Keep photos"}
              </Button>
            </div>
          </div>
        </div>
      }
    >
      <fieldset disabled={applying || !agentReady} className="short-plan">
        <div hidden={focusedReview} className="short-controls">
          <div className="short-head">
            <div className="short-scope">
              <strong title={shootName}>{shootName}</strong>
              <span>
                {initial.agentRevision ? "Agent request · " : ""}{wedding ? "Wedding · " : story && "Story · "}All {total.toLocaleString()} photos ·
                Includes hidden · Beta
              </span>
            </div>
            <div className="short-target">
              <SizeField
                total={total}
                exact={exact}
                value={size}
                setValue={(next) => {
                  inspect(false)
                  setSize(next)
                }}
              />
            </div>
            <button
              ref={optionButton}
              type="button"
              className="short-options"
              aria-expanded={optionsOpen}
              aria-controls="shortlist-options"
              onClick={() => showOptions(!optionsOpen)}
            >
              <SlidersHorizontal size={15} aria-hidden /> Options
            </button>
          </div>
          <div id="shortlist-options" hidden={!optionsOpen}>
            <div className="short-controls-inner">
              <div>
                <div className="short-method">
                  <div className="sl-options" role="group" aria-label="How to choose photos">
                    {["Variety", "Exact count", "Timeline", "Story"].map((m) => (
                      <button
                        key={m}
                        type="button"
                        aria-pressed={method === m}
                        onClick={() => selectMethod(m)}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                  <p>
                    {story
                      ? (plan?.story?.unavailable
                        ? `${plan.story.unavailable} missing subject readings. Check the selection.`
                        : "Balance people, details and moments across the day.")
                      : spread
                      ? "Spread the count across the day by capture time."
                      : exact
                        ? "Choose the highest scores first."
                        : "Favor different scenes and avoid similar photos."}
                  </p>
                </div>
                {spread && (personal || plan?.personal_available) && <label className="flex items-start gap-2 text-[var(--ink)]">
                  <input type="checkbox" className="mt-1" checked={personal}
                    onChange={(event) => { inspect(false); setPersonalMode(event.target.checked) }} />
                  <span>Personal timeline{plan?.personal_name && ` · ${plan.personal_name}`}<small className="block short-note">
                    {plan?.personal
                      ? `${plan.personal.changed} swaps · ${plan.personal.measured} of ${total} photos analyzed · ${quantity(plan.personal.shoots, "shoot")}`
                      : "Use your local profile to choose between similar frames."}
                    {plan?.personal?.ready === false && " · Learning, baseline order"}
                    {!!plan?.personal?.toReview && ` · ${plan.personal.toReview} exceptions to review`}
                  </small></span>
                </label>}
                {story && <label className="flex items-start gap-2 text-[var(--ink)]">
                  <input type="checkbox" className="mt-1" checked={weddingMode}
                    onChange={(event) => setWeddingMode(event.target.checked)} />
                  <span>Wedding moments<small className="block short-note">Check for missing moments with the local wedding model.</small></span>
                </label>}
                <label className="flex items-start gap-2 text-[var(--ink)]">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={avoidBlinks}
                    onChange={(e) => {
                      inspect(false)
                      setAvoidBlinks(e.target.checked)
                    }}
                  />
                  Skip closed or partial eye warnings
                </label>
                <div className="short-keep" data-testid="shortlist-required">
                  <label>
                    <span>Always include</span>
                    <select
                      value={mustKeep?.source ?? "none"}
                      onChange={(event) => {
                        const source = event.currentTarget.value
                        inspect(false)
                        inspectPhotos(false)
                        requirePhotos(
                          source === "none"
                            ? undefined
                            : source === "stars" || source === "story"
                              ? { source }
                              : initial.mustKeep,
                        )
                      }}
                    >
                      <option value="none">No extra group</option>
                      <option value="stars">Five stars</option>
                      <option value="story">Saved story</option>
                      {initial.mustKeep && ["files", "photos"].includes(initial.mustKeep.source) && (
                        <option value={initial.mustKeep.source}>{keepLabel(initial.mustKeep.source)}</option>
                      )}
                    </select>
                  </label>

                  {mustKeep?.source === "stars" && <p>Ratings may be automatic.</p>}
                </div>
              </div>
              <div className="short-impact">
                <div className="short-equivalent">
                  {size.percent && validTarget
                    ? quantity(target, "photo") + " of " + total.toLocaleString()
                    : validTarget
                      ? (target / total).toLocaleString(undefined, {
                          style: "percent",
                          maximumFractionDigits: 1,
                        }) + " of this shoot"
                      : ""}
                </div>
                {guide?.suggested && !pinned.length && !excluded.length ? (
                  <div className="short-suggestion">
                    <button
                      type="button"
                      onClick={() => {
                        inspect(false)
                        setSize({ count: guide.suggested!, percent: false })
                      }}
                    >
                      Suggested · {quantity(guide.suggested, "photo")}
                    </button>
                    <details>
                      <summary>Why?</summary>
                      <p>
                        {guide.protected ? quantity(guide.protected, "protected flag") + " plus " : ""}
                        {quantity(guide.additionalBursts, "burst")} with an eligible photo without blur or eye
                        warnings. This estimates size only. The method below chooses the photos.
                      </p>
                    </details>
                  </div>
                ) : guide && !guide.suggested ? (
                  <p className="short-note">
                    {guide.unscored
                      ? "Score " + quantity(guide.unscored, "more photo") + " for a suggestion."
                      : "No reliable size suggestion for this shoot."}
                  </p>
                ) : null}

                {plan && (
                  <>
                    <p>
                      {plan.capacity != null
                        ? "Maximum " + plan.capacity.toLocaleString()
                        : quantity(plan.available_ids.length, "adjustable photo")}{" "}
                      · {total - plan.available_ids.length} locked or unscored
                    </p>
                    {plan.story && (
                      <details className="short-note">
                        <summary>{plan.wedding ? "Wedding moments" : "Story breakdown"}</summary>
                        {plan.wedding && <p>{plan.wedding.summary.restored} added for coverage · {plan.wedding.summary.uncovered} to consider · {plan.wedding.summary.unclassified} unclear</p>}
                        <p>Estimated from local previews. A scene label can be wrong.</p>
                        {plan.wedding?.summary.coverage ? (
                          <table aria-label="Estimated wedding coverage" className="w-full text-right tabular-nums">
                            <thead><tr><th className="text-left">Category</th><th>Shoot</th><th>Shortlist</th></tr></thead>
                            <tbody>{Object.entries(plan.wedding.summary.coverage).filter(([, row]) => row.shoot > 0).map(([name, row]) =>
                              <tr key={name}><th scope="row" className="text-left font-normal">{name}</th>
                                <td>{row.shoot}</td><td>{row.shortlist}</td></tr>)}</tbody>
                          </table>
                        ) : Object.entries(plan.wedding?.summary.moments ?? plan.story.chapters).sort((a, b) => b[1] - a[1]).map(([chapter, count]) =>
                          <div key={chapter}>{chapter} · {count}</div>
                        )}
                        {plan.story.uncertain > 0 && <div>Unmeasured · {plan.story.uncertain}</div>}
                      </details>
                    )}
                    {plan.timeline && plan.timeline.periods > 1 && (
                      <div className="short-timeline">
                        <strong>
                          {plan.timeline.covered} of {plan.timeline.periods} time periods
                        </strong>
                        <svg
                          viewBox={"0 0 " + plan.timeline.periods + " 1"}
                          preserveAspectRatio="none"
                          aria-hidden
                        >
                          {plan.timeline.slots.map((included, i) => (
                            <rect
                              key={i}
                              x={i}
                              y={0}
                              width={0.84}
                              height={1}
                              fill={included ? "var(--accent)" : "var(--line)"}
                            />
                          ))}
                        </svg>
                        <span>
                          10-minute periods with photos
                          {plan.timeline.untimed ? " · " + plan.timeline.untimed + " without time" : ""}
                        </span>
                      </div>
                    )}
                    <p>
                      {quantity(plan.scenes, "scene")} represented
                      {plan.missing_scenes > 0 ? " · " + plan.missing_scenes + " outside" : ""}
                    </p>
                    {other &&
                      plan.timeline &&
                      (other.replaced ? (
                        <details className="short-compare" data-testid="size-compare">
                          <summary>Compare with {alternative}</summary>
                          <table aria-label="Same size comparison">
                            <thead>
                              <tr>
                                <th scope="col">At {target.toLocaleString()}</th>
                                <th scope="col">Now</th>
                                <th scope="col">{alternative}</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr>
                                <th scope="row">Time periods</th>
                                <td>{plan.timeline.covered}</td>
                                <td>{other.covered}</td>
                              </tr>
                              <tr>
                                <th scope="row">Scenes</th>
                                <td>{plan.scenes}</td>
                                <td>{other.scenes}</td>
                              </tr>
                              <tr>
                                <th scope="row">Eye warnings</th>
                                <td>{plan.warning_ids.length}</td>
                                <td>{other.eyeWarnings}</td>
                              </tr>
                              <tr>
                                <th scope="row">Uncertain eyes</th>
                                <td>{other.currentEyesUncertain}</td>
                                <td>{other.eyesUncertain}</td>
                              </tr>
                            </tbody>
                          </table>
                          <p>{quantity(other.replaced, "different photo")} · Same size</p>
                          <div className="short-compare-actions">
                            {plan.differences && (
                              <button
                                type="button"
                                aria-pressed={comparing}
                                onClick={() => {
                                  inspectPhotos(false)
                                  inspect(true)
                                }}
                              >
                                See differences
                              </button>
                            )}
                            <button type="button" onClick={() => selectMethod(alternative)}>
                              Preview {alternative}
                            </button>
                          </div>
                        </details>
                      ) : (
                        <p>{alternative} chooses the same photos.</p>
                      ))}
                  </>
                )}
                {undoShortlist && (
                  <button className="underline" disabled={blocked} onClick={() => void undoShortlist()}>
                    Undo last shortlist
                  </button>
                )}
              </div>
            </div>
          </div>
          {exactNote && (
            <div className="short-retry">
              <button type="button" onClick={() => void refresh()}>
                Refresh shortlist
              </button>
            </div>
          )}
          {impact && (!!impact.warning_ids.length || !!impact.exception_ids.length) && (
            <p className="short-note">
              Required photos · {impact.warning_ids.length} with eye warnings · {impact.exception_ids.length}{" "}
              marked duplicate or misfire
            </p>
          )}
          {plan && !exact && plan.selected < target && (
            <p className="short-note">Fewer distinct photos are available than requested.</p>
          )}
          {pinned.length + excluded.length > 0 && (
            <div className="short-changes">
              <span>
                {pinned.length} pinned · {excluded.length} left out
              </span>
              <button className="underline" type="button" onClick={() => setOverrides({})}>
                Clear changes
              </button>
            </div>
          )}
        </div>
        {plan && frames && (
          <ShortlistReview
            escapeRef={shortlistEscape}
            heading={
              checking
                ? mustKeep
                  ? keepLabel(mustKeep.source)
                  : "Five stars outside the cut"
                : comparing
                  ? "Compare"
                  : undefined
            }
            action={
              !focusedReview && (impact || outside.length > 0) ? (
                <button
                  ref={reviewButton}
                  type="button"
                  className="short-review-open"
                  title={
                    impact
                      ? "See which photos are required and what changed"
                      : "Review omitted five-star ratings"
                  }
                  aria-label={impact ? "Review impact" : "See omitted five stars"}
                  onClick={() => {
                    inspect(false)
                    inspectPhotos(true)
                  }}
                >
                  {impact && mustKeep
                    ? keepLabel(mustKeep.source) + " · " + impact.ids.length
                    : outside.length + " five-star omitted"}
                  <span aria-hidden>↗</span>
                </button>
              ) : undefined
            }
            key={plan.revision + ":" + comparing + ":" + checking}
            exitImpact={checking ? backToPlan : undefined}
            exitComparison={comparing ? () => inspect(false) : undefined}
            plan={plan}
            frames={frames}
            overrides={overrides}
            change={(id, choice) =>
              setOverrides((prev) => {
                const next = { ...prev }
                if (choice) next[id] = choice
                else delete next[id]
                return next
              })
            }
          />
        )}
        {!plan && (
          <div className="short-placeholder" aria-hidden>
            {!exactNote && validTarget && Array.from({ length: 12 }, (_, i) => <i key={i} />)}
          </div>
        )}
      </fieldset>
    </Modal>
  )
}
