import { useEffect, useEffectEvent, useState, useMemo, useRef } from "react"
import {
  Check,
  ChevronRight,
  Columns2,
  Folder,
  History,
  LockKeyhole,
  MessagesSquare,
  Search,
  SlidersHorizontal,
  Sparkles,
  X,
} from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { PartPicker } from "./StudioMatchParts.tsx"
import { StudioVersionMatch } from "./StudioVersionMatch.tsx"
import { versionRuns, type VersionRun } from "../lib/studioVersionMatch.ts"
import { renderUrl } from "../lib/api.ts"
import { profile, src } from "../lib/chatExamples.ts"
import { asCount, preference, type Frame } from "../lib/studioTools.ts"
import { canMatch, heldNames, protection, type Part } from "../lib/studioBrief.ts"
import { resolve, type Entry, type Kind, type Look, type Opened } from "../lib/studioConversations.ts"
import { request, type Notebook } from "../lib/useStudioConversations.ts"
import {
  borrowHolds,
  borrowTargets,
  lastMoves,
  sourceNames,
  sources,
  versions,
  verifySource,
  type LookDraft,
  type LookPicker,
  type PreviewMove,
  selectedSource,
} from "../lib/studioBorrow.ts"
import "../styles/studio-borrow.css"

type Catalog = { items: Entry[]; profiles: Look[] }
type Props = {
  book: Notebook
  shoot: string
  frames: Frame[]
  rev: number
  picker: LookPicker
  close: () => void
  preview: (draft: LookDraft) => Promise<void>
}
const icons = { chat: MessagesSquare, project: Folder, agent: Sparkles }
function reason(e: unknown) {
  return e instanceof Error ? e.message : "Couldn’t load looks. Try again."
}
function description(values: Record<string, number>, held: string[] = []) {
  return Object.entries(values)
    .filter(([k]) => !held.includes(k))
    .map(([k, n]) => preference(k, n, false))
    .join(" · ")
}
export function StudioBorrow(props: Props) {
  const {
    book,
    shoot,
    frames,
    rev,
    picker: { target, request: initial },
    close,
  } = props
  const [data, setData] = useState<Catalog>()
  const [error, fail] = useState("")
  const [busy, wait] = useState(false)
  const [attempt, retry] = useState(0)
  const [query, search] = useState(initial.query)
  const [kind, filter] = useState<Kind | undefined>(initial.kind)
  const [selected, choose] = useState("")
  const [view, inspect] = useState<{ source: Entry; runs: VersionRun[]; take?: number }>()
  const [browse, showLibrary] = useState(false)
  const here = initial.here && !browse
  const requested = browse ? undefined : initial.take
  const rows = useMemo(
    () =>
      here
        ? (data?.items ?? []).filter((r) => r.id === book.current.id && !r.archived)
        : sources(data?.items ?? [], book.current.id, query, kind),
    [book.current.id, data, query, kind, here],
  )
  const source = selectedSource(rows, selected)
  const byId = useMemo(() => new Map(frames.map((f) => [f.id, f])), [frames])
  const projects = useMemo(
    () => new Map(data?.items.filter((r) => r.kind === "project" && !r.archived).map((r) => [r.id, r.title])),
    [data],
  )
  const photos = target.ids.slice(0, 3).flatMap((id) => byId.get(id) ?? [])
  const flush = useEffectEvent(() => book.sync())
  useEffect(() => {
    let live = true
    const load = async () => {
      if (initial.here) await flush()
      return request<Catalog>(shoot, "list")
    }
    load()
      .then((value) => {
        if (live) setData(value)
      })
      .catch((e) => {
        if (live) fail(reason(e))
      })
    return () => {
      live = false
    }
  }, [shoot, attempt, initial.here])
  const reload = () => {
    inspect(undefined)
    fail("")
    setData(undefined)
    retry((n) => n + 1)
  }
  function move(by: number) {
    const row = source ? rows[rows.indexOf(source) + by] : rows[0]
    if (row) {
      choose(row.id)
      document.getElementById("sy-source-" + row.id)?.scrollIntoView({ block: "nearest" })
    }
  }
  return (
    <Modal
      open
      wide
      xl={!!view}
      title={view ? "Compare on your photos" : "Use a saved look"}
      testId="studio-borrow"
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <div className="sy-borrow">
        <button className="sb-close" aria-label="Close saved looks" disabled={busy} onClick={close}>
          <X />
        </button>
        {view && data ? (
          <StudioVersionMatch
            {...props}
            {...view}
            items={data.items}
            busy={busy}
            wait={wait}
            reload={reload}
            back={() => {
              showLibrary(true)
              inspect(undefined)
            }}
          />
        ) : (
          <>
            <div className="sb-target">
              {photos.slice(0, 3).map((f) => (
                <img key={f.id} alt="" src={renderUrl(f.id, "after", rev)} />
              ))}
              <span>
                {photos.length === 1 ? photos[0].filename : asCount(target.ids.length) + " selected"}
              </span>
            </div>
            <div className="sb-layout">
              <div className="sb-library">
                <label>
                  <Search />
                  <input
                    autoFocus
                    placeholder="Find a look by name"
                    type="search"
                    value={query}
                    onChange={(e) => {
                      showLibrary(true)
                      search(e.target.value)
                      choose("")
                    }}
                    disabled={busy}
                    onKeyDown={(e) => {
                      if (e.nativeEvent.isComposing) return
                      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                        e.preventDefault()
                        move(e.key === "ArrowDown" ? 1 : -1)
                      }
                      if (e.key === "Enter" && source) {
                        e.preventDefault()
                        document.getElementById("sy-source-" + source.id)?.focus()
                      }
                    }}
                    aria-label="Search saved looks"
                  />
                </label>
                <div className="sb-filters" role="group" aria-label="Look sources">
                  {([undefined, "chat", "project", "agent"] as const).map((k) => (
                    <button
                      key={k ?? "all"}
                      disabled={busy}
                      aria-pressed={k === kind}
                      onClick={() => {
                        showLibrary(true)
                        filter(k)
                        choose("")
                      }}
                    >
                      {k ? sourceNames[k] + "s" : "All"}
                    </button>
                  ))}
                </div>
                <div role="group" aria-label="Saved looks" className="sb-list">
                  {rows.map((row) => {
                    const Icon = icons[row.kind]
                    const thumb = row.setup.examples[0]
                    const filename = row.frame && byId.get(row.frame)?.edited ? row.frame : undefined
                    const url = thumb
                      ? src(shoot, { ...thumb, owner: row.id })
                      : filename
                        ? renderUrl(filename, "after", rev)
                        : undefined
                    return (
                      <button
                        key={row.id}
                        id={"sy-source-" + row.id}
                        onClick={() => choose(row.id)}
                        aria-pressed={source === row}
                        disabled={busy}
                        onKeyDown={(e) => {
                          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                            e.preventDefault()
                            const next = rows[rows.indexOf(row) + (e.key === "ArrowDown" ? 1 : -1)]
                            if (next) {
                              choose(next.id)
                              document.getElementById("sy-source-" + next.id)?.focus()
                            }
                          }
                        }}
                      >
                        <span>{url ? <img loading="lazy" src={url} alt="" /> : <Icon />}</span>
                        <span>
                          <strong>{row.title}</strong>
                          <small>
                            {projects.get(row.setup.project) || sourceNames[row.kind]} ·{" "}
                            {new Date(row.updated).toLocaleDateString(undefined, {
                              month: "short",
                              day: "numeric",
                            })}
                          </small>
                        </span>
                        {source === row && <ChevronRight />}
                      </button>
                    )
                  })}
                  {data && !rows.length && (
                    <p>{query ? "No matches. Try another name." : "No other saved looks here yet."}</p>
                  )}
                </div>
              </div>
              {error ? (
                <div role="alert">
                  {error}
                  <button onClick={reload}>Retry</button>
                </div>
              ) : !data ? (
                <p role="status">Loading your looks…</p>
              ) : source ? (
                <Details
                  key={source.id}
                  {...props}
                  source={source}
                  catalog={data}
                  inspect={inspect}
                  requested={requested}
                  exact={
                    !!here ||
                    selected === source.id ||
                    source.title.localeCompare(query, undefined, { sensitivity: "base" }) === 0
                  }
                  busy={busy}
                  wait={wait}
                  reload={reload}
                />
              ) : rows.length ? (
                <div className="sb-empty">
                  <MessagesSquare />
                  <strong>Choose a source</strong>
                  <p>Several looks share a name. Select one to check its settings and examples.</p>
                </div>
              ) : (
                <div className="sb-empty">
                  <SlidersHorizontal />
                  <strong>{query ? "Try a different search" : "Save your first look"}</strong>
                  <p>
                    {query
                      ? "Search for a chat, project or assistant by name."
                      : "Add instructions, an editing profile or examples in Chat settings. Other chats in this shoot can try that look."}
                  </p>
                  {(query || kind) && (
                    <button
                      onClick={() => {
                        showLibrary(true)
                        search("")
                        filter(undefined)
                        choose("")
                      }}
                    >
                      Show all
                    </button>
                  )}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </Modal>
  )
}

function Details({
  source,
  catalog,
  shoot,
  book,
  frames,
  picker,
  preview,
  busy,
  wait,
  reload,
  inspect,
  requested,
  exact,
}: Props & {
  source: Entry
  catalog: Catalog
  busy: boolean
  wait: (b: boolean) => void
  reload: () => void
  inspect: (view: { source: Entry; runs: VersionRun[]; take?: number }) => void
  requested?: number
  exact: boolean
}) {
  const { target, request: initial } = picker
  const context = resolve(source, catalog.items)
  const { examples, changes, profile: id } = context
  const style = catalog.profiles.find((p) => p.id === id)
  const hasBrief = !!id || !!Object.keys(changes).length
  const [mode, select] = useState<"brief" | "moves" | "choose" | number>(
    requested !== undefined
      ? "choose"
      : (initial.example ?? (initial.recent ? "moves" : hasBrief ? "brief" : examples.length ? 0 : "moves")),
  )
  const [part, setPart] = useState<Part>(target.part !== "all" ? target.part : initial.part)
  const strip = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (typeof mode !== "number") return
    const photos = strip.current
    const active = photos?.children[mode] as HTMLElement | undefined
    if (photos && active)
      photos.scrollLeft = active.offsetLeft - (photos.clientWidth - active.offsetWidth) / 2
  }, [mode])
  const [moves, setMoves] = useState<PreviewMove | null>()
  const [runs, setRuns] = useState<VersionRun[]>([])
  const [error, fail] = useState("")
  useEffect(() => {
    if (source.kind !== "chat" || !source.count) return
    let live = true
    request<Opened>(shoot, "open", { id: source.id })
      .then((value) => {
        if (!live) return
        verifySource(versions([source]), [value])
        const saved = versionRuns(value.events)
        setRuns(saved)
        if (requested !== undefined && exact && saved.length)
          inspect({ source, runs: saved, take: requested })
        setMoves(lastMoves(value.events) ?? null)
      })
      .catch((e) => {
        if (live) fail(reason(e))
      })
    return () => {
      live = false
    }
  }, [shoot, source, requested, exact, inspect])
  const held = borrowHolds(target, book.context.preserve, context.preserve)
  const locked = protection(held, part)
  const photo = typeof mode === "number" ? examples[mode] : undefined
  const available = mode === "moves" ? moves?.changes : mode === "brief" && !id ? changes : undefined
  const summary = description(mode === "moves" ? (moves?.changes ?? {}) : changes, locked)
  let targets: string[] = []
  let issue = ""
  try {
    targets = borrowTargets(target, frames, photo?.kind === "frame" ? photo.id : undefined)
  } catch (e) {
    issue = reason(e)
  }
  const disabled =
    issue ||
    (mode === "choose"
      ? runs.length
        ? "Choose a comparison or another saved look."
        : source.count && moves === undefined
          ? "Looking for saved versions…"
          : "This chat has no saved comparisons."
      : "") ||
    (context.missing || book.context.missing
      ? "A linked project or assistant is unavailable."
      : context.blocked.length || book.context.blocked.length
        ? "Clarify the settings to protect before matching."
        : mode === "brief" && id && !style
          ? "This profile version is unavailable."
          : mode === "moves" && !moves
            ? source.kind === "chat" && source.count && moves === undefined
              ? "Checking the last preview…"
              : "Choose a look with editing instructions, a profile, examples or a slider preview."
            : typeof mode === "number" && !photo
              ? "Choose an available example."
              : (available && !summary) || !canMatch(locked, "all")
                ? "These adjustments are protected. Choose another look."
                : "")
  async function run() {
    if (busy || disabled) return
    wait(true)
    fail("")
    try {
      await preview({
        id: source.id,
        versions: versions(context.layers),
        part,
        index: typeof mode === "number" ? mode : undefined,
        recent: mode === "moves",
      })
    } catch (e) {
      fail(reason(e))
    } finally {
      wait(false)
    }
  }
  return (
    <div className="sb-detail">
      <div className="sb-content">
        <small>
          {sourceNames[source.kind]}
          {context.project ? " · " + context.project.title : ""}
        </small>
        <h3>{source.title}</h3>
        {!!runs.length && (
          <button
            type="button"
            className="sb-method sb-versions"
            disabled={busy}
            onClick={() => inspect({ source, runs, take: requested })}
          >
            <Columns2 />
            <span>
              <strong>
                {runs.length > 1
                  ? "Compare saved versions"
                  : "Compare " + runs[0].stack.takes.length + " versions"}
              </strong>
              <small>{picker.group ? "Try on your selection" : "Try on this photo"}</small>
            </span>
            <ChevronRight />
          </button>
        )}
        {hasBrief && (
          <button
            className="sb-method"
            aria-pressed={mode === "brief"}
            disabled={busy}
            onClick={() => select("brief")}
          >
            <SlidersHorizontal />
            <span>
              <strong>{style ? profile(style) : id ? "Profile unavailable" : "Editing instructions"}</strong>
              {(!id || !!description(changes, locked)) && (
                <small>{description(changes, locked) || "Protected by your settings"}</small>
              )}
            </span>
            {mode === "brief" && <Check />}
          </button>
        )}
        {moves && (
          <button
            className="sb-method"
            aria-pressed={mode === "moves"}
            disabled={busy}
            onClick={() => select("moves")}
          >
            <History />
            <span>
              <strong>Last slider preview</strong>
              <small>{description(moves.changes, locked) || "Protected by your settings"}</small>
            </span>
            {mode === "moves" && <Check />}
          </button>
        )}
        {!!examples.length && (
          <>
            <strong className="sb-label">
              Example photos{description(changes, locked) ? " · with instructions" : ""}
            </strong>
            <div className="sb-examples" ref={strip}>
              {examples.map((example, i) => (
                <button
                  key={example.owner + ":" + i}
                  aria-pressed={mode === i}
                  aria-label={"Match example " + (i + 1)}
                  disabled={busy}
                  onClick={() => select(i)}
                >
                  <img alt="" src={src(shoot, example)} />
                  <span>{i + 1}</span>
                  {mode === i && <Check />}
                </button>
              ))}
            </div>
          </>
        )}
        {mode === "moves" && moves && (
          <p>Relative adjustments from a preview. It may never have been applied.</p>
        )}
        {photo && (
          <p>
            {targets.length < target.ids.length
              ? "The example stays unchanged."
              : "Example " + (Number(mode) + 1) + " selected."}
          </p>
        )}
      </div>
      <div className="sb-bottom">
        {target.part === "all" ? (
          <PartPicker part={part} choose={setPart} base={held} disabled={busy} />
        ) : (
          <strong>{part === "light" ? "Light only" : "Color only"}</strong>
        )}
        {!!locked.length && (
          <p>
            <LockKeyhole />
            Keep {heldNames(locked)}
          </p>
        )}
        {error ? (
          <p role="alert">
            {error} <button onClick={reload}>Refresh</button>
          </p>
        ) : disabled ? (
          <p role="status">{disabled}</p>
        ) : null}
        <button className="sb-preview" disabled={!!disabled || busy || !!error} onClick={run}>
          {busy ? "Preparing preview…" : targets.length ? "Preview " + asCount(targets.length) : "Preview"}
        </button>
      </div>
    </div>
  )
}
