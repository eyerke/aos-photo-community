import { useMemo, useEffect, useRef, useState } from "react"
import { ChevronLeft, ChevronRight, ScanFace, Check, ArrowRight, Undo2, Plus } from "lucide-react"
import {
  chooseBurst,
  burstChanges,
  type BurstChoices,
  type NamedBurst,
  type ChoiceIntent,
  type SwitchResult,
} from "../lib/burstChoices.ts"
import { api, previewUrl } from "../lib/api.ts"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { SurveyPhoto } from "./SurveyPhoto.tsx"
import { fit, type SurveyFocus } from "./geometry.ts"
import "../styles/survey.css"
import "../styles/alternatives.css"

const reason = {
  eyes: "Check a possible blink",
  uncertain: "Compare the eyes",
  detail: "Check face detail",
  burst: "Compare the moment",
  check: "Check focus and expression",
}
const eyeLabel = { open: "No eye warning", unknown: "Eyes uncertain", warning: "Check eyes", none: "" }
type Photo = {
  id: string
  filename: string
  faces: number[][]
  eyes: keyof typeof eyeLabel
  soft: boolean
  similar: boolean
  time: string | null
}
const eyeReading = { open: "No warning", unknown: "Unclear", partial: "Check eyes", closed: "Check eyes" }
type Track = { boxes: (number[] | null)[]; eyes: (keyof typeof eyeReading | null)[] }
type Option = {
  id: string
  reason: keyof typeof reason
  match: number[][]
  comparison?: { current: number; alternative: number; matched: number; status: string }
  tracks?: Track[]
}
function groupSize(o: Option) {
  return o.comparison ? Math.max(o.comparison.current, o.comparison.alternative) : 0
}
function guidance(o: Option) {
  const c = o.comparison
  if (c?.status === "unmatched")
    return c.matched ? c.matched + " of " + groupSize(o) + " main faces matched" : "No reliable face match"
  if (c?.status === "uncertain") return "Check eyes in the alternative"
  return reason[o.reason]
}
function trackLabel(t: Track, side: number) {
  const eye = t.eyes[side]
  if (!eye) return "No match · Fit"
  return (t.boxes[1 - side] ? "" : "Unmatched · ") + eyeReading[eye]
}
function matching(all: Pair[], include: (o: Option) => boolean) {
  return all.map((p) => ({ ...p, options: p.options.filter(include) })).filter((p) => p.options.length > 0)
}
type Pair = { id: string; options: Option[] }
type Plan = { revision: string; flagged: number; pairs: Pair[]; photos: Record<string, Photo> }
type Props = {
  sid: string
  name: string
  named?: NamedBurst | { intent: "both" | "replace"; id: string; revision: string }
  target?: string
  focusSet?: "eyes" | "long" | "groups"
  close: () => void
  verify?: () => Promise<unknown>
  applied: (r: SwitchResult, ids: string[]) => void
}
const explain = (e: unknown) => (e instanceof Error ? e.message : "Couldn't check this shoot. Try again.")
function shown(photo: Photo) {
  return [
    photo.time?.slice(11, 19),
    eyeLabel[photo.eyes],
    photo.soft ? "Soft focus" : "",
    photo.similar ? "Near duplicate" : "",
  ]
    .filter(Boolean)
    .join(" · ")
}
export function ShortlistAlternatives({ sid, name, target, focusSet, named, verify, applied, close }: Props) {
  const endpoint = "/shoots/" + sid + "/shortlist/alternatives"
  const binding = useMemo(
    () => (named && "id" in named ? { partner: { id: named.id, intent: named.intent } } : { named }),
    [named],
  )
  const [plan, show] = useState<Plan>()
  const [attempt, again] = useState(0)
  const [error, fail] = useState("")
  const [busy, work] = useState(false)
  const saving = useRef(false)
  const [index, go] = useState(0)
  const [focus, zoom] = useState<SurveyFocus>(fit)
  const [trackIndex, inspect] = useState(0)
  const [choices, setChoices] = useState<BurstChoices>({})
  const [options, choose] = useState<Record<string, number>>({})
  const [confirm, review] = useState(false)
  const [ready, load] = useState<Record<string, boolean>>({})
  const [view, filter] = useState<"all" | "eyes" | "long" | "groups">(focusSet ?? "all")
  const [bright, brighten] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    api<Plan>(endpoint, {
      method: "POST",
      signal: controller.signal,
      body: JSON.stringify({ action: "preview", frame: target, ...binding }),
    })
      .then((p) => {
        if (controller.signal.aborted) return
        if (named) {
          if ("id" in named && p.revision !== named.revision)
            throw Error("This pair changed. Ask the agent to check the burst again.")
          const single = p.pairs[0]
          if (p.pairs.length !== 1 || single.options.length !== 1)
            throw Error("I couldn't verify that pair. Check the filenames in Choose.")
          setChoices(
            chooseBurst({}, single.id, single.options[0].id, named.intent === "both" ? "extra" : "switch"),
          )
        }
        show(p)
      })
      .catch((e) => {
        if (!controller.signal.aborted) fail(explain(e))
      })
    return () => controller.abort()
  }, [endpoint, target, attempt, named, binding])

  const photos = plan?.photos ?? {}
  const all = plan?.pairs ?? []
  const eyes = matching(all, (o) => o.reason === "eyes")
  const groups = matching(all, (o) => groupSize(o) > 1)
  const long = all.filter((p) => p.options.length >= 4)
  const sets = [
    ["all", "All", all],
    ["eyes", "Eye changes", eyes],
    ["groups", "Groups", groups],
    ["long", "Long bursts", long],
  ] as const
  const pairs = sets.find(([id]) => id === view)?.[2] ?? all
  const hasFilter = (rows: Pair[]) =>
    rows.length > 0 &&
    (rows.length !== all.length || rows.some((p, i) => p.options.length !== all[i].options.length))
  const pair = pairs[index]
  const anchor = pair?.id
  const option = pair?.options[options[anchor] ?? 0]
  const tracks = option?.tracks ?? []
  const track = tracks[trackIndex] ?? tracks[0]
  const cycling = !!focus.faces && tracks.length > 1
  function moveTrack(by: number) {
    inspect((i) => (i + by + tracks.length) % tracks.length)
  }
  const left = photos[anchor],
    right = photos[option?.id]
  const { swaps, additions, count, after, request } = burstChanges(choices, plan?.flagged ?? 0)
  const replacement = choices[anchor]?.replacement
  const extras = choices[anchor]?.extras ?? []
  const chosen = !!right && replacement === right.id
  const extra = !!right && extras.includes(right.id)
  const activeIndex = options[anchor] ?? 0
  const strip = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = strip.current
    if (!el) return
    const current = el.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')
    if (current) el.scrollLeft = current.offsetLeft - (el.clientWidth - current.offsetWidth) / 2
  }, [anchor, activeIndex, confirm])
  const canChoose = left && right && ready[left.id] && ready[right.id]
  function jump(n: number) {
    if (n < 0 || n >= pairs.length || busy) return
    brighten(false)
    zoom(fit)
    go(n)
  }
  function setAlternate(id: string, n: number) {
    if (!pair || n < 0 || n >= pair.options.length) return
    zoom(fit)
    choose((prev) => ({ ...prev, [id]: n }))
  }
  function mark(intent: ChoiceIntent) {
    if (!canChoose || busy || confirm || error || !anchor) return
    setChoices((prev) => chooseBurst(prev, anchor, right.id, intent))
    if (intent !== "extra") jump(index + 1)
  }
  function refresh() {
    if (saving.current) return
    brighten(false)
    show(undefined)
    load({})
    fail("")
    zoom(fit)
    go(0)
    filter(focusSet ?? "all")
    review(false)
    choose({})
    setChoices({})
    again((x) => x + 1)
  }
  function inspectFaces() {
    if (!left || !right || (!left.faces.length && !right.faces.length)) return
    inspect(0)
    zoom(focus.faces ? fit : { ...fit, faces: true })
  }
  async function save() {
    if (!plan || saving.current || !count || (named ? !canChoose : !confirm) || error) return
    saving.current = true
    work(true)
    try {
      await verify?.()
      const result = await api<SwitchResult>(endpoint, {
        method: "POST",
        body: JSON.stringify({
          frame: target,
          action: "apply",
          revision: plan.revision,
          ...request,
          ...binding,
        }),
      })
      if (
        result.swapped !== swaps.length ||
        (result.added ?? 0) !== additions.length ||
        result.flagged !== after ||
        !result.undo
      )
        throw Error("Check the current flags before trying again.")
      applied(
        result,
        [...swaps, ...additions].map(([, to]) => to),
      )
    } catch (e) {
      fail(explain(e))
    } finally {
      saving.current = false
      work(false)
    }
  }
  function back() {
    if (focus.faces || focus.scale) {
      zoom(fit)
      return true
    }
    if (confirm) {
      review(false)
      return true
    }
    return false
  }
  return (
    <Modal
      open
      xl
      title={
        named
          ? named.intent === "both"
            ? "Keep both photos?"
            : "Switch the flag?"
          : confirm
            ? "Review flag changes"
            : "Compare alternatives"
      }
      focusTitle
      testId="shortlist-alternatives"
      onOpenChange={(open) => {
        if (!open && !saving.current) {
          if (!named && count && !error) {
            zoom(fit)
            review(true)
          } else close()
        }
      }}
      onEscapeKeyDown={(e) => {
        if (busy || back()) e.preventDefault()
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (busy || confirm || error || e.metaKey || e.altKey || e.ctrlKey || !left) return
        const key = e.key.toLowerCase()
        if (cycling && (key === "arrowup" || key === "arrowdown")) {
          e.preventDefault()
          if (!e.repeat) moveTrack(key === "arrowup" ? -1 : 1)
          return
        }
        if (!["arrowright", "arrowleft", "[", "]", "f", "b", "1", "2", "3"].includes(key)) return
        e.preventDefault()
        if (e.repeat) return
        if (key === "arrowright") jump(index + 1)
        else if (key === "arrowleft") jump(index - 1)
        else if (key === "[" || key === "]") setAlternate(anchor, activeIndex + (key === "]" ? 1 : -1))
        else if (key === "f") inspectFaces()
        else if (key === "b") brighten(!bright)
        else if (!named) mark(key === "1" ? "current" : key === "2" ? "switch" : "extra")
      }}
      footer={
        <div className="alt-footer">
          <span role="status">
            {plan &&
              all.length > 0 &&
              !error &&
              (named
                ? named.intent === "both"
                  ? plan.flagged.toLocaleString() + " → " + after.toLocaleString() + " flagged"
                  : plan.flagged.toLocaleString() + " flagged before and after"
                : confirm
                  ? "Only flags change. Stars and edits stay with each photo."
                  : count
                    ? additions.length
                      ? plan.flagged.toLocaleString() + " → " + after.toLocaleString() + " flagged"
                      : count + " chosen for review"
                    : "No changes yet")}
          </span>
          <Button disabled={busy} onClick={close}>
            {count ? "Cancel" : "Close"}
          </Button>
          {named ? (
            !error && (
              <Button
                variant="primary"
                disabled={!canChoose || busy}
                data-testid="apply-named-pair"
                onClick={() => void save()}
              >
                {busy ? "Saving…" : named.intent === "both" ? "Keep both" : "Switch flag"}
              </Button>
            )
          ) : error ? (
            <Button disabled={busy} onClick={refresh}>
              {count ? "Clear and refresh" : "Try again"}
            </Button>
          ) : confirm ? (
            <>
              <Button disabled={busy} onClick={() => review(false)}>
                Back
              </Button>
              <Button
                disabled={!count || busy}
                variant="primary"
                data-testid="apply-switches"
                onKeyDown={(e) => {
                  if (e.repeat) e.preventDefault()
                }}
                onClick={(e) => {
                  if (e.detail <= 1) void save()
                }}
              >
                {busy
                  ? "Saving…"
                  : additions.length && swaps.length
                    ? "Switch " + swaps.length + " · Add " + additions.length
                    : (additions.length ? "Add " : "Switch ") + count + (count === 1 ? " photo" : " photos")}
              </Button>
            </>
          ) : (
            !!pairs.length && (
              <Button
                disabled={!count}
                variant="primary"
                onClick={() => {
                  zoom(fit)
                  review(true)
                }}
              >
                Review changes{count ? " (" + count + ")" : ""}
              </Button>
            )
          )}
        </div>
      }
    >
      <div className="alt-compare">
        <div className="alt-meta">
          <strong>{name}</strong>
          <span>
            {named
              ? "id" in named
                ? "Agent request · Two photos"
                : "Two named photos"
              : target
                ? "One flagged photo"
                : "Entire shoot · All flags"}
          </span>
        </div>
        {error ? (
          <p className="alt-note" role="alert">
            {error}
          </p>
        ) : !plan ? (
          <p className="alt-note" role="status">
            Checking bursts…
          </p>
        ) : !all.length ? (
          <p className="alt-note" role="status">
            {!plan.flagged
              ? "Flag a photo first."
              : target
                ? "No available alternative for this flag. Manual decisions are protected."
                : "No flagged photos have an available alternative in the same burst. Manual decisions are protected."}
          </p>
        ) : !pairs.length ? (
          <p className="alt-note" role="status">
            {view === "groups"
              ? "No available pair has multiple main faces. Try comparing all alternatives."
              : view === "eyes"
                ? "No flagged photo has a matching face with a clearer eye reading in this burst review."
                : "No flagged photo has four or more available alternatives."}
          </p>
        ) : confirm ? (
          <div className="alt-summary">
            {additions.length ? (
              <p role="status">
                <strong>
                  {plan.flagged.toLocaleString()} → {after.toLocaleString()} flagged
                </strong>{" "}
                · {additions.length} extra {additions.length === 1 ? "photo" : "photos"}
                {swaps.length ? " · " + swaps.length + (swaps.length === 1 ? " switch" : " switches") : ""}
              </p>
            ) : (
              <p>{plan.flagged} flagged before and after. Each new flag replaces the photo on its left.</p>
            )}
            {Object.entries(choices).map(([a, group]) => (
              <section className="burst-group" key={a} aria-label={"Changes for " + photos[a].filename}>
                <div className="burst-tile">
                  <PhotoThumb src={previewUrl(a, "original", plan.revision)} />
                  <span>{group.replacement ? "Replace" : "Keep"}</span>
                  <strong>{photos[a].filename}</strong>
                </div>
                {group.replacement ? (
                  <ArrowRight className="burst-join" size={17} />
                ) : (
                  <Plus className="burst-join" size={17} />
                )}
                <div className="burst-result">
                  {[...(group.replacement ? [group.replacement] : []), ...group.extras].map((b) => (
                    <div key={b} className="burst-tile">
                      <PhotoThumb src={previewUrl(b, "original", plan.revision)} />
                      <span>{b === group.replacement ? "Switch to" : "Add"}</span>
                      <strong>{photos[b].filename}</strong>
                      <button
                        disabled={busy}
                        aria-label={"Remove change to " + photos[b].filename}
                        title="Remove this change"
                        onClick={() => {
                          setChoices((prev) => chooseBurst(prev, a, b, "remove"))
                          if (count === 1) review(false)
                        }}
                      >
                        <Undo2 size={14} />
                      </button>
                    </div>
                  ))}
                </div>
              </section>
            ))}
          </div>
        ) : (
          <>
            <div className="alt-bar">
              <div role="group" aria-label="Compare flagged photos">
                {!target &&
                  sets.some(([key, , rows]) => hasFilter(rows) || focusSet === key) &&
                  sets.map(
                    ([key, label, rows]) =>
                      rows.length > 0 &&
                      (key === "all" || hasFilter(rows) || focusSet === key) && (
                        <button
                          key={key}
                          aria-pressed={view === key}
                          title={
                            key === "eyes"
                              ? "Possible blinks with a different reading on the same tracked face"
                              : key === "groups"
                                ? "Multiple main faces detected in either capture"
                                : key === "long"
                                  ? "Four or more alternatives for this flag"
                                  : "All available comparisons"
                          }
                          onClick={() => {
                            filter(key)
                            choose({})
                            brighten(false)
                            go(0)
                            zoom(fit)
                          }}
                        >
                          {label} {rows.length}
                        </button>
                      ),
                  )}
              </div>
              {pairs.length > 1 ? (
                <div className="alt-pages">
                  <button disabled={!index} aria-label="Previous burst" onClick={() => jump(index - 1)}>
                    <ChevronLeft />
                  </button>
                  <span aria-live="polite">
                    {index + 1} of {pairs.length}
                  </span>
                  <button
                    disabled={index >= pairs.length - 1}
                    aria-label="Next burst"
                    onClick={() => jump(index + 1)}
                  >
                    <ChevronRight />
                  </button>
                </div>
              ) : (
                <span />
              )}
              <div>
                <button
                  aria-pressed={bright}
                  title="Brighten both previews for inspection only (B)"
                  onClick={() => brighten(!bright)}
                >
                  {bright ? "Reset light" : "Brighten"}
                </button>
                {(left.faces.length > 0 || right.faces.length > 0) && (
                  <button aria-pressed={!!focus.faces} title="Inspect faces (F)" onClick={inspectFaces}>
                    <ScanFace />
                    {focus.faces ? "Fit" : "Faces"}
                  </button>
                )}
              </div>
            </div>
            <div className="alt-pair">
              {[left, right].map((photo, i) => (
                <div className="alt-side" key={photo.id}>
                  <div className="burst-position">
                    <span>
                      {i === 0
                        ? "Current flag"
                        : named
                          ? "Alternative"
                          : "Alternative " + (activeIndex + 1) + " of " + pair.options.length}
                    </span>
                    {(i === 0 ? replacement || extras.length : chosen || extra) ? (
                      <strong>
                        {i === 0 ? (replacement ? "Replace" : "Keep") : chosen ? "Switch to" : "Add"}
                      </strong>
                    ) : null}
                  </div>
                  <div className="alt-image" data-lift={bright}>
                    <SurveyPhoto
                      key={anchor + ":" + right.id + ":" + i}
                      frame={photo}
                      originalRevision={plan.revision}
                      active={i === 1 ? chosen || extra : !replacement}
                      busy={busy}
                      focus={focus}
                      setFocus={zoom}
                      onFocus={() => zoom(focus.scale || focus.faces ? fit : { ...fit, scale: 1 })}
                      faceLabel={track ? trackLabel(track, i) : undefined}
                      faces={
                        track
                          ? track.boxes[i]
                            ? [track.boxes[i]]
                            : []
                          : option.match.length === 2
                            ? [
                                option.match[i],
                                ...photo.faces.filter((b) => b.some((v, j) => v !== option.match[i][j])),
                              ]
                            : photo.faces
                      }
                      onReady={(ok) => load((prev) => ({ ...prev, [photo.id]: ok }))}
                    />
                    {ready[photo.id] === false && <span role="alert">Preview unavailable</span>}
                  </div>
                  <div className="alt-caption">
                    <strong>{photo.filename}</strong>
                    <span>{shown(photo)}</span>
                  </div>
                </div>
              ))}
            </div>
            {named ? (
              <p className="named-note">
                {named.intent === "both"
                  ? "Keep the current flag and add the photo on the right."
                  : "Move the flag from the left photo to the right."}{" "}
                Ratings and edits stay with each photo.
              </p>
            ) : (
              <div className="alt-decisions" role="group" aria-label="Choose photos from this burst">
                <button
                  className="alt-choose"
                  disabled={!canChoose}
                  aria-keyshortcuts="1"
                  onClick={() => mark("current")}
                >
                  {replacement ? "Restore current" : extras.length ? "Keep choices" : "Keep current"}
                  <kbd aria-hidden>1</kbd>
                </button>
                <button
                  className="alt-choose"
                  disabled={!canChoose}
                  aria-keyshortcuts="2"
                  aria-pressed={chosen}
                  title="Replace the current flag with this photo"
                  onClick={() => mark("switch")}
                >
                  {chosen && <Check size={14} />}
                  {chosen ? "Chosen" : "Use alternative"}
                  <kbd aria-hidden>2</kbd>
                </button>
                <button
                  className="alt-choose"
                  disabled={!canChoose}
                  aria-keyshortcuts="3"
                  aria-pressed={extra}
                  title={
                    extra ? "Remove this extra flag" : "Add this photo to the shortlist and keep comparing"
                  }
                  onClick={() => mark("extra")}
                >
                  {extra ? <Check size={14} /> : <Plus size={14} />}
                  {extra
                    ? "Remove extra"
                    : (replacement && !chosen) || extras.length
                      ? "Also keep"
                      : "Keep both"}
                  <kbd aria-hidden>3</kbd>
                </button>
              </div>
            )}
            <div className="alt-bottom">
              {cycling ? (
                <div className="alt-pages" role="group" aria-label="Compare faces">
                  <button
                    title="Previous face (↑)"
                    aria-label="Previous face"
                    aria-keyshortcuts="ArrowUp"
                    onClick={() => moveTrack(-1)}
                  >
                    <ChevronLeft size={16} />
                  </button>
                  <span aria-live="polite">
                    Face {trackIndex + 1} of {tracks.length}
                  </span>
                  <button
                    title="Next face (↓)"
                    aria-label="Next face"
                    aria-keyshortcuts="ArrowDown"
                    onClick={() => moveTrack(1)}
                  >
                    <ChevronRight size={16} />
                  </button>
                </div>
              ) : (
                <strong>{guidance(option)}</strong>
              )}
              <span>
                {!named && pair.options.length > 1 && <span className="alt-keys">[ ] Browse · </span>}
                {!focus.faces && tracks.length > 1 ? "F Inspect faces · " : ""}
                {bright ? "Brightened for review only" : "Original previews"}
              </span>
            </div>
            {pair.options.length > 1 && (
              <div className="alt-strip" ref={strip} role="group" aria-label="Other captures in this burst">
                {pair.options.map((o, n) => (
                  <button
                    key={o.id}
                    aria-pressed={o.id === right.id}
                    aria-description={
                      o.id === replacement
                        ? "Replaces current"
                        : extras.includes(o.id)
                          ? "Extra photo"
                          : undefined
                    }
                    aria-label={"Compare " + photos[o.id].filename}
                    onClick={() => setAlternate(anchor, n)}
                  >
                    <PhotoThumb src={previewUrl(o.id, "original", plan.revision)} />
                    {(o.id === replacement || extras.includes(o.id)) && <Check size={16} />}
                  </button>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </Modal>
  )
}
