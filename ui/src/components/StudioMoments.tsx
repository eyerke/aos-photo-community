import { useEffect, useMemo, useState } from "react"
import {
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  LoaderCircle,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react"
import { Button } from "./ui/button.tsx"
import { Input } from "./ui/input.tsx"
import { Modal } from "./ui/dialog.tsx"
import { previewUrl, renderUrl } from "../lib/api.ts"
import { asCount, post, type Frame } from "../lib/studioTools.ts"
import { apart, type RelatedSearch } from "../lib/studioMoments.ts"
import "../styles/studio-moments.css"

type Result = {
  id: string
  seconds: number | null
  otherCamera: boolean
  edited: boolean
  protected: boolean
}
type Report = {
  frame: string
  scope: string
  mode: string
  revision: string
  total: number
  compared: number
  matches: number
  edited: boolean
  items: Result[]
  unavailable: number
  excluded: number
  untimed: number
  outside: number
  cameraFiltered: number
}
const describe = (error: unknown) =>
  error instanceof Error ? error.message : "Check the selected photos again."
const groupNames = {
  group: "Agent selection",
  shoot: "Whole shoot",
  shortlist: "Shortlist",
  edited: "Edited photos",
  stars: "Five stars",
}
const step = 6
export function StudioMoments({
  sid,
  frames,
  start,
  rev,
  close,
  openPhoto,
  match,
}: {
  sid: string
  frames: Frame[]
  start: RelatedSearch
  rev: number
  close: () => void
  openPhoto: (id: string) => void
  match: (group: string[], first: number, changes?: Record<string, number>, instruction?: string) => void
}) {
  const byId = useMemo(() => new Map(frames.map((f) => [f.id, f])), [frames])
  const [query, search] = useState(start)
  const [report, results] = useState<Report>()
  const [error, fail] = useState("")
  const [saving, checking] = useState(false)
  const [offset, page] = useState(0)
  const [focus, inspect] = useState<string>()
  const [chosen, choose] = useState<string[]>([])
  const [reset, ask] = useState<RelatedSearch | "close">()
  const [review, confirm] = useState<number>()
  const endpoint = sid + "/related"
  const [custom, describeEdit] = useState(false)
  const [instruction, writeEdit] = useState("")
  const [issue, clarify] = useState("")
  const typing = custom || !report?.edited
  const agent = query.scope === "group"
  const anchor = byId.get(query.frame)
  const [originals, showOriginals] = useState(false)
  const selected = report?.items.filter((r) => chosen.includes(r.id)) ?? []
  const first = selected.filter((r) => !r.edited).length
  const final = review !== undefined
  const list = final ? selected : (report?.items ?? [])
  const startAt = Math.min(review ?? offset, Math.floor(Math.max(0, list.length - 1) / step) * step)
  const current = list.find((x) => x.id === focus)
  const canCompare = !!current && (report?.edited || current.edited)
  const initial = canCompare && originals
  const detail = (id: string, edited?: boolean) =>
    edited && !initial ? renderUrl(id, "after", rev) : previewUrl(id, "original", rev)
  const visible = list.slice(startAt, startAt + step)
  const changes = query.like.length + query.avoid.length
  const count = selected.length
  const title = current ? "Compare photos" : final ? "Review " + asCount(count) : "Find related photos"
  const name = (id: string) => byId.get(id)?.filename ?? "Photo unavailable"
  const isMoment = query.mode === "moment"

  useEffect(() => {
    let alive = true
    post<Report>(endpoint, { action: "search", ...query })
      .then((data) => {
        if (!alive) return
        if (
          data.frame !== query.frame ||
          data.mode !== query.mode ||
          data.scope !== query.scope ||
          !byId.has(query.frame) ||
          data.items.some((x) => !byId.has(x.id))
        ) {
          fail("The shoot changed. Reopen your search.")
          return
        }
        results(data)
      })
      .catch((e) => {
        if (alive) fail(describe(e))
      })
    return () => {
      alive = false
    }
  }, [endpoint, query, byId])

  function change(next: RelatedSearch | "close") {
    if (saving) return
    if (count && !reset) {
      ask(next)
      return
    }
    if (next === "close") {
      close()
      return
    }
    page(0)
    showOriginals(false)
    inspect(undefined)
    choose([])
    confirm(undefined)
    results(undefined)
    writeEdit("")
    describeEdit(false)
    clarify("")
    fail("")
    ask(undefined)
    search({ ...next })
  }
  function refine(id: string, field: "like" | "avoid") {
    const before = query[field]
    const next = before.includes(id) ? before.filter((x) => x !== id) : [...before, id]
    if (next.length > 3) return
    const other = field === "like" ? "avoid" : "like"
    change({ ...query, [field]: next, [other]: query[other].filter((x) => x !== id) })
  }
  function toggle(id: string) {
    if (saving || reset) return
    clarify("")
    if (chosen.includes(id)) {
      choose(chosen.filter((x) => x !== id))
      if (final) {
        inspect(undefined)
        if (count === 1) confirm(undefined)
      }
    } else if (count < 60) choose([...chosen, id])
  }
  function turn(n: number) {
    if (reset || saving) return
    if (current) {
      const next = list[list.indexOf(current) + n]
      if (next) inspect(next.id)
    } else if (startAt + n * step >= 0 && startAt + n * step < list.length) {
      ;(final ? confirm : page)(startAt + n * step)
    }
  }
  function back() {
    if (saving) return
    if (reset) ask(undefined)
    else if (current) {
      showOriginals(false)
      ;(final ? confirm : page)(Math.floor(list.indexOf(current) / step) * step)
      inspect(undefined)
    } else if (final) confirm(undefined)
    else change("close")
  }
  async function proceed() {
    if (!report || saving || !count || reset || error) return
    if (typing && !instruction.trim()) return
    checking(true)
    clarify("")
    try {
      const checked = await post<{ group: string[]; first: number; changes?: Record<string, number> }>(
        endpoint,
        {
          action: "check",
          ...query,
          revision: report.revision,
          selected: chosen,
          instruction: typing ? instruction.trim() : undefined,
        },
      )
      if (
        checked.group.length !== count ||
        checked.group.some((x, i) => x !== selected[i].id) ||
        checked.first !== first ||
        !!checked.changes !== typing
      )
        throw Error("Check the selected photos again.")
      match(checked.group, checked.first, checked.changes, typing ? instruction.trim() : undefined)
    } catch (e) {
      if (typing) clarify(describe(e))
      else fail(describe(e))
      checking(false)
    }
  }
  const index = current ? list.indexOf(current) : startAt
  const pages = (current || list.length > step) && (
    <div className="sm-pages">
      <Button
        size="sm"
        variant="ghost"
        disabled={saving || !index}
        aria-label="Previous results"
        onClick={() => turn(-1)}
      >
        <ChevronLeft size={16} />
      </Button>
      <span>
        {index + 1}
        {!current && visible.length > 1 ? "–" + (startAt + visible.length) : ""} of {list.length}
      </span>
      <Button
        size="sm"
        variant="ghost"
        disabled={saving || index + (current ? 1 : step) >= list.length}
        aria-label="Next results"
        onClick={() => turn(1)}
      >
        <ChevronRight size={16} />
      </Button>
    </div>
  )
  const feedback = (item: Result) =>
    !final && (
      <div className="sm-vote">
        {(["like", "avoid"] as const).map((field) => {
          const picked = query[field].includes(item.id)
          const text = field === "like" ? "More like " : "Less like "
          return (
            <button
              key={field}
              disabled={!picked && query[field].length === 3}
              title={text + "this"}
              aria-pressed={picked}
              aria-label={text + name(item.id)}
              onClick={() => refine(item.id, field)}
            >
              {field === "like" ? <ThumbsUp size={14} /> : <ThumbsDown size={14} />}
            </button>
          )
        })}
      </div>
    )
  const include = (item: Result) =>
    !item.protected && (
      <button
        className="sm-include"
        aria-pressed={chosen.includes(item.id)}
        disabled={saving || (count >= 60 && !chosen.includes(item.id))}
        onClick={() => toggle(item.id)}
        aria-label={"Include " + name(item.id)}
        title="Include for editing"
      >
        <Check size={15} />
      </button>
    )
  const card = (item: Result) => (
    <figure key={item.id} data-selected={chosen.includes(item.id)}>
      <button
        disabled={saving}
        className="sm-open"
        onClick={() => inspect(item.id)}
        aria-label={"Compare " + name(item.id)}
        title={name(item.id)}
      >
        <img src={previewUrl(item.id, "screen", rev)} alt={name(item.id)} />
      </button>
      <figcaption>
        {include(item)}
        <span title={name(item.id)}>
          {apart(item.seconds)}
          {item.otherCamera && !query.other && <small>Other camera</small>}
          {item.protected && <small>Protected</small>}
        </span>
        {feedback(item)}
      </figcaption>
    </figure>
  )
  const main = reset ? (
    <div className="sm-footer">
      <Button onClick={() => ask(undefined)}>Keep choices</Button>
      <Button variant="danger" onClick={() => change(reset)}>
        Clear choices
      </Button>
    </div>
  ) : (
    <div className="sm-footer">
      <Button variant="ghost" disabled={saving} onClick={back}>
        {(current || final) && <ChevronLeft size={14} />}
        {current ? "Grid" : final ? "Keep choosing" : "Close"}
      </Button>
      {current ? (
        <>
          {feedback(current)}
          {include(current)}
          <Button
            disabled={!!count}
            title={count ? "Clear your choices before changing the attached photo" : ""}
            onClick={() => openPhoto(current.id)}
          >
            Use in chat
          </Button>
        </>
      ) : error ? (
        <Button onClick={() => change({ ...query, like: [], avoid: [] })}>Check again</Button>
      ) : !report ? null : final ? (
        <>
          <span>
            {first
              ? asCount(first) + (first === 1 ? " needs" : " need") + " a first edit"
              : "Nothing changes until you approve"}
          </span>
          <Button variant="primary" disabled={saving || (typing && !instruction.trim())} onClick={proceed}>
            {saving ? "Checking…" : first ? "Review first edits" : typing ? "Preview edit" : "Preview look"}
            <ArrowRight size={14} />
          </Button>
        </>
      ) : (
        <>
          <span>
            {count
              ? asCount(count) + " chosen"
              : !list.length
                ? ""
                : "Open a photo to compare or choose photos to edit."}
          </span>
          {list.length > 0 && (
            <Button variant="primary" disabled={!count} onClick={() => confirm(0)}>
              {count ? "Review " + asCount(count) : "Review choices"}
            </Button>
          )}
        </>
      )}
    </div>
  )
  return (
    <Modal
      xl
      open
      focusTitle
      testId="studio-moments"
      title={reset ? "Clear your choices?" : title}
      onOpenChange={(show) => {
        if (!show) back()
      }}
      onEscapeKeyDown={(e) => {
        e.preventDefault()
        back()
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.target instanceof HTMLInputElement || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          turn(e.key === "ArrowRight" ? 1 : -1)
          e.preventDefault()
        }
      }}
      footer={main}
    >
      {reset ? (
        <p>
          Changing the search or closing it clears {asCount(count)} from this selection. Your photos and edits
          stay as they are.
        </p>
      ) : (
        <>
          <div className="sm-heading">
            {final && !current ? (
              report?.edited ? (
                <div className="sl-options" role="group" aria-label="Choose an edit">
                  {["Match look", "Describe an edit"].map((label, i) => (
                    <button
                      key={label}
                      disabled={saving}
                      aria-pressed={custom === !!i}
                      onClick={() => {
                        describeEdit(!!i)
                        clarify("")
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              ) : (
                <strong>Describe an edit</strong>
              )
            ) : current ? (
              <strong>
                {name(current.id)} · {apart(current.seconds)}
              </strong>
            ) : agent ? (
              <strong>
                {isMoment ? "Same moment" : "Similar photos"} · {query.group?.length} from agent
                {query.other ? " · Other camera" : ""}
              </strong>
            ) : (
              <>
                <div className="sl-options" role="group" aria-label="Search for">
                  {(["similar", "moment"] as const).map((mode) => (
                    <button
                      key={mode}
                      aria-pressed={mode === query.mode}
                      onClick={() => {
                        if (mode !== query.mode) change({ ...query, mode, like: [], avoid: [] })
                      }}
                    >
                      {mode === "similar" ? "Similar photos" : "Same moment"}
                    </button>
                  ))}
                </div>
                <button
                  className="sm-filter"
                  aria-pressed={query.other}
                  onClick={() => change({ ...query, other: !query.other, like: [], avoid: [] })}
                >
                  {query.other && <Check size={13} />}Other camera
                </button>
                <span>{groupNames[query.scope]}</span>
              </>
            )}
            {canCompare && (
              <button className="sm-filter" aria-pressed={initial} onClick={() => showOriginals(!initial)}>
                {initial && <Check size={13} />} Originals
              </button>
            )}
            {pages}
          </div>
          {error ? (
            <p role="alert" className="sm-empty">
              {error}
            </p>
          ) : !report ? (
            <p className="sm-empty" role="status">
              <LoaderCircle className="animate-spin" size={18} />
              Finding related photos…
            </p>
          ) : (
            <>
              <div className="sm-work" data-focus={!!current}>
                <figure className="sm-reference">
                  <img
                    key={detail(query.frame, report.edited)}
                    src={detail(query.frame, report.edited)}
                    alt={"Reference " + anchor?.filename}
                  />
                  <figcaption>
                    <strong>{anchor?.filename}</strong>
                    <span>
                      {initial ? "Original reference" : report.edited ? "Reference edit" : "Reference"}
                    </span>
                  </figcaption>
                  {!current && !final && (
                    <p>
                      {isMoment
                        ? "Similar scenes within 90 seconds, using camera clocks."
                        : "Ranked by visual similarity across the collection."}
                    </p>
                  )}
                </figure>
                {current ? (
                  <figure className="sm-reference">
                    <img
                      key={detail(current.id, current.edited)}
                      src={detail(current.id, current.edited)}
                      alt={name(current.id)}
                    />
                    <figcaption>
                      <strong>{name(current.id)}</strong>
                      <span>
                        {current.edited && !initial ? "Current edit" : "Original preview"}
                        {current.otherCamera ? " · Other camera" : ""}
                      </span>
                    </figcaption>
                  </figure>
                ) : !list.length ? (
                  <div className="sm-empty" role="status">
                    <strong>No close matches here</strong>
                    <p>
                      {changes
                        ? "Reset examples to see the original results."
                        : agent
                          ? "Ask the agent for a different selection."
                          : query.other
                            ? "Turn off Other camera to include more photos."
                            : isMoment
                              ? "Try Similar photos to look beyond this moment."
                              : "Visual matches need enough shared detail."}
                    </p>
                  </div>
                ) : (
                  <div className="sm-results" data-count={visible.length}>
                    {visible.map(card)}
                  </div>
                )}
              </div>
              {!current && !final && (
                <>
                  <div className="sm-coverage">
                    <span role="status">
                      {report.compared} of {report.total} others compared
                      {report.cameraFiltered ? " · " + report.cameraFiltered + " filtered by camera" : ""}
                      {report.outside ? " · " + report.outside + " outside 90s" : ""}
                      {report.unavailable ? " · " + report.unavailable + " unavailable" : ""}
                      {report.untimed ? " · " + report.untimed + " without time" : ""}
                      {report.excluded ? " · " + report.excluded + " excluded" : ""}
                      {report.matches > list.length ? " · Top " + list.length + " shown" : ""}
                    </span>
                    <span>Thumbs refine only this search.</span>
                  </div>
                  {!!changes && (
                    <div className="sm-feedback">
                      {(["like", "avoid"] as const).flatMap((field) =>
                        query[field].map((id) => (
                          <button
                            key={id}
                            aria-label={
                              "Remove " + (field === "like" ? "more" : "less") + " like " + name(id)
                            }
                            onClick={() => refine(id, field)}
                          >
                            <img src={previewUrl(id)} alt="" />
                            {field === "like" ? "More" : "Less"} like {name(id)} <X size={13} />
                          </button>
                        )),
                      )}
                      <button onClick={() => change({ ...query, like: [], avoid: [] })}>
                        Reset examples
                      </button>
                    </div>
                  )}
                </>
              )}
              {final && !current && typing && (
                <div className="sm-instruction">
                  <Input
                    aria-label="Edit chosen photos"
                    placeholder="A little brighter and warmer, or exposure +⅓ EV, highlights −15"
                    maxLength={240}
                    disabled={saving}
                    value={instruction}
                    onChange={(e) => {
                      writeEdit(e.target.value)
                      clarify("")
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                        e.preventDefault()
                        void proceed()
                      }
                    }}
                  />
                  {issue && <div role="alert">{issue}</div>}
                </div>
              )}
              {final && !current && (
                <p className="sm-coverage">
                  {first
                    ? "Review missing first edits next. Undoing the adjustment keeps those first edits."
                    : "Compare the proposed change in the next step."}
                </p>
              )}
            </>
          )}
        </>
      )}
    </Modal>
  )
}
