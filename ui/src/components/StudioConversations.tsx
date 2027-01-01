import { comparisonRuns } from "../lib/studioVersions.ts"
import { PartPicker } from "./StudioMatchParts.tsx"
import { SelectionLink } from "./StudioSavedSelection.tsx"
import type { SavedPhotos } from "../lib/studioSaved.ts"
import { heldNames, protection, type Part } from "../lib/studioBrief.ts"
import { LockKeyhole } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import {
  Archive,
  ArchiveRestore,
  Columns2,
  GitBranch,
  ArrowLeft,
  ChevronRight,
  Check,
  Folder,
  ImagePlus,
  MessagesSquare,
  Pencil,
  Pin,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
  History,
  Eye,
  EyeOff,
  SlidersHorizontal,
} from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { api, previewUrl } from "../lib/api.ts"
import { asCount, preference, type Library, type Frame } from "../lib/studioTools.ts"
import { levels } from "../lib/useGuidance.ts"
import {
  draftFrom,
  type SetupRequest,
  fresh,
  interpret,
  resolve,
  withParent,
  type Example,
  type Kind,
  type Entry,
  type Setup,
  type Turn,
  type Look,
} from "../lib/studioConversations.ts"
import { request, type Notebook } from "../lib/useStudioConversations.ts"
import "../styles/studio-conversations.css"

import { profile, src, read } from "../lib/chatExamples.ts"
type Start = (entry: Entry, turns?: Turn[], temporary?: boolean, frame?: string) => void
type Props = {
  book: Notebook
  shoot: string
  name: string
  frames: Frame[]
  start: Start
  close: () => void
  edit: boolean
  resumeReview?: (chat: Entry, events: Turn[]) => Promise<void>
  proposal?: SetupRequest | Entry
  refresh: (chat: Entry) => void
}
const names = { chat: "chat", project: "project", agent: "assistant" }
const note = (e: unknown) => (e instanceof Error ? e.message : "Try opening conversations again.")
function styleText(changes: Record<string, number>) {
  return Object.entries(changes)
    .map(([k, n]) => preference(k, n, false))
    .join(" · ")
}
export function ChatLook({
  book,
  shoot,
  edit,
  preview,
  minimal,
  disabled,
}: {
  book: Notebook
  shoot: string
  edit: () => void
  minimal: boolean
  preview: (index: number) => void
  disabled: boolean
}) {
  const { agent, project, profile: id, examples, changes, missing, layers } = book.context
  const look = book.profiles.find((p) => p.id === id)
  const title = agent?.title || project?.title || (look ? profile(look) : "Chat settings")
  const style = styleText(changes)
  const pause = book.context.blocked.length > 0
  const notes = layers.map((l) => l.setup.instructions).filter(Boolean)
  if (!agent && !project && !id && !examples.length && !notes.length && !missing && !book.context.level)
    return null
  return (
    <div className="nb-look">
      <button className="nb-identity" aria-label="Edit chat setup" disabled={disabled} onClick={edit}>
        <span>{project ? <Folder /> : <Sparkles />}</span>
        <span>
          <strong>{title}</strong>
          <small>
            {missing
              ? "Restore linked settings"
              : [
                  agent || project ? (look ? profile(look) : id ? "Profile unavailable" : "") : "",
                  !look && !id ? style || (!book.context.preserve.length && notes.at(-1)) : undefined,
                  book.context.preserve.length ? "Keep " + heldNames(book.context.preserve) : "",
                ]
                  .filter(Boolean)
                  .join(" · ") || "Chat settings"}
          </small>
        </span>
        <SlidersHorizontal />
      </button>
      {pause && (
        <button className="nb-clarify" disabled={disabled} onClick={edit}>
          Clarify what to protect <ChevronRight />
        </button>
      )}
      {!minimal && !pause && (!!examples.length || !!style || !!id) && (
        <div className="nb-strip">
          {!!(id || style) && (
            <button
              className="nb-preview"
              disabled={disabled || missing || (!!id && !look)}
              onClick={() => preview(-1)}
            >
              <Eye />
              Preview look
            </button>
          )}
          {examples.map((x, i) => (
            <button
              disabled={disabled || missing}
              key={x.owner + x.id}
              onClick={() => preview(i)}
              aria-label={"Match example " + (i + 1)}
              title={"Match example " + (i + 1) + " with style adjustments"}
            >
              <img src={src(shoot, x)} alt="" />
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export function LookStart({
  part,
  choose,
  book,
  shoot,
  active,
  disabled,
  preview,
  add,
}: {
  book: Notebook
  shoot: string
  active: string
  disabled: boolean
  preview: (index: number, part: Part) => void
  add: () => void
  part: Part
  choose: (part: Part) => void
}) {
  const { examples, profile: id, changes, preserve } = book.context
  const look = book.profiles.find((p) => p.id === id)
  const held = new Set(protection(preserve, part))
  const profileReady = id ? !!look : Object.keys(changes).some((k) => !held.has(k))
  return (
    <section className="nb-start" aria-label="Start with an example">
      <h2>What should match?</h2>
      <p>Choose an example to preview on this photo. Adjust the strength before you apply it.</p>
      <div className="sy-parts">
        <PartPicker part={part} base={preserve} choose={choose} disabled={disabled} />
      </div>
      <div className="nb-examples">
        {examples.map((x, i) => {
          const same = x.kind === "frame" && x.id === active
          const name = "Example " + (i + 1)
          return (
            <button
              key={x.owner + x.id}
              disabled={disabled || same}
              aria-label={"Match example " + (i + 1)}
              title={same ? "This is the current photo" : "Preview " + name.toLowerCase()}
              onClick={() => preview(i, part)}
            >
              <img src={src(shoot, x)} alt="" loading="lazy" />
              <span>{same ? "Current" : name}</span>
            </button>
          )
        })}
      </div>
      {profileReady && (
        <button
          className="nb-apply"
          aria-label="Preview look"
          disabled={disabled}
          onClick={() => preview(-1, part)}
        >
          <Eye />
          <strong>Preview {look?.name || "my look"}</strong>
          <ChevronRight />
        </button>
      )}
      <button className="nb-add" disabled={disabled} onClick={add}>
        <ImagePlus />
        Match another photo
      </button>
    </section>
  )
}

export function PastTurns({
  events,
  frames,
  resume,
  revision,
  pick,
  branch,
  preview,
  versions,
  disabled,
}: {
  events: Turn[]
  frames: Frame[]
  resume: (saved: SavedPhotos) => void
  revision: number
  pick: (frame: string) => void
  branch?: (count: number) => void
  preview: (turn: Turn) => void
  versions: (turn: Turn, through: number) => void
  disabled: boolean
}) {
  const [limit, more] = useState(40)
  if (!events.length) return null
  const shown = events.slice(-limit)
  const { groups, folded } = comparisonRuns(shown)
  const latestSet = shown.map((t) => !!t.selection).lastIndexOf(true)
  const photos = new Map(frames.map((f) => [f.id, f]))
  return (
    <div className="nb-past">
      {events.length > limit && (
        <button disabled={disabled} onClick={() => more((n) => n + 40)}>
          Show earlier messages
        </button>
      )}
      {shown.map((t, i) => {
        const f = t.frame && photos.get(t.frame)
        const stack = t.versions
        if (folded.has(i) && f) return null
        const run = groups.get(i)
        if (stack && f && run) {
          const offset = events.length - shown.length
          return (
            <section key={offset + i} aria-label={"Saved comparison for " + f.filename} className="nb-run">
              <button
                className="nb-comparison"
                type="button"
                disabled={disabled}
                aria-label={"Compare " + stack.takes.length + " versions of " + f.filename}
                onClick={() => versions(t, offset + i + 1)}
              >
                <img src={previewUrl(f.id)} alt="" loading="lazy" />
                <span>
                  <strong>Compare {stack.takes.length} versions</strong>
                  <small>
                    {f.filename} ·{" "}
                    {stack.against
                      ? "Versions " + stack.against + " and " + stack.take
                      : "Version " + stack.take}
                  </small>
                </span>
                <Columns2 />
              </button>
              {run.map((n, step) => {
                const reply = shown[n]
                const previous = step > 0 ? shown[run[step - 1]] : undefined
                const comparing = !!previous && (previous.versions?.take ?? 1) === reply.versions?.take
                const question =
                  folded.has(n - 1) && shown[n - 1]?.role === "user" ? shown[n - 1].text : undefined
                return (
                  <div className="nb-step" key={n}>
                    <details>
                      <summary>
                        <span>
                          {comparing ? <Columns2 aria-label="Comparison" /> : (reply.versions?.take ?? 1)}
                        </span>
                        <span>{question || styleText(reply.changes!)}</span>
                        <ChevronRight />
                      </summary>
                      <p>
                        {Object.entries(reply.changes!)
                          .map(([key, value]) => preference(key, value, true))
                          .join(" · ")}
                      </p>
                      <button disabled={disabled} className="nb-reuse" onClick={() => preview(reply)}>
                        <Eye /> Preview these changes
                      </button>
                    </details>
                    {branch && (
                      <button
                        disabled={disabled}
                        className="nb-fork"
                        aria-label="Start a new chat from here"
                        title="Start a new chat from here"
                        onClick={() => branch(offset + n + 1)}
                      >
                        <GitBranch />
                      </button>
                    )}
                  </div>
                )
              })}
            </section>
          )
        }
        return (
          <div key={events.length - shown.length + i} className={t.role === "user" ? "sy-user" : "nb-reply"}>
            {t.changes ? (
              <details className="nb-saved">
                <summary>{styleText(t.changes)}</summary>
                <p>
                  {Object.entries(t.changes)
                    .map(([key, n]) => preference(key, key === "Exposure2012" ? n : Math.round(n), true))
                    .join(" · ")}
                </p>
              </details>
            ) : (
              t.text
            )}
            {t.selection && i === latestSet && (
              <SelectionLink
                saved={t.selection}
                frames={frames}
                disabled={disabled}
                open={resume}
                revision={revision}
              />
            )}
            {f && !stack && !t.selection && t.role === "studio" && t.frame !== shown[i + 1]?.frame && (
              <button className="nb-jump" disabled={disabled} onClick={() => pick(f.id)}>
                <img alt="" loading="lazy" src={previewUrl(f.id)} />
                {f.filename}
                <ChevronRight />
              </button>
            )}
            {t.role === "studio" && (
              <div className="nb-turn-tools">
                {t.selection && i !== latestSet && (
                  <button
                    disabled={disabled}
                    aria-label={"Review earlier selection of " + asCount(t.selection.count)}
                    onClick={() => resume(t.selection!)}
                  >
                    <History /> {asCount(t.selection.count)}
                  </button>
                )}
                {t.changes && f && !stack && (
                  <button
                    disabled={disabled}
                    className="nb-reuse"
                    title="Compare these adjustments on the current photo"
                    onClick={() => preview(t)}
                  >
                    <Eye />
                    Preview these changes
                  </button>
                )}
                {branch && (
                  <button
                    disabled={disabled}
                    aria-label="Start a new chat from here"
                    title="Start a new chat from here"
                    onClick={() => branch(events.length - shown.length + i + 1)}
                  >
                    <GitBranch />
                  </button>
                )}
              </div>
            )}
          </div>
        )
      })}
      <small>
        <History />
        Conversation saved on this Mac
      </small>
    </div>
  )
}
export function ConversationShelf({
  book,
  shoot,
  name,
  frames,
  start,
  close,
  edit,
  proposal,
  refresh,
  resumeReview,
}: Props) {
  const [kind, tab] = useState<Kind>("chat")
  const [archived, archive] = useState(false)
  const [project, filter] = useState("")
  const [q, search] = useState("")
  const [hits, results] = useState<{ q: string; ids: string[] }>()
  const [draft, configure] = useState<Entry>()
  const [remove, confirm] = useState<Entry>()
  const [busy, work] = useState(false)
  const [error, fail] = useState("")
  const [ready, loaded] = useState(false)
  const [attempt, reload] = useState(0)
  const load = book.load
  const initial = useRef(load)
  useEffect(() => {
    let live = true
    initial
      .current()
      .then((row) => {
        if (live) {
          loaded(true)
          if (edit) {
            if (!proposal) configure(row)
            else if ("setup" in proposal) configure(proposal)
            else configure(draftFrom(row, proposal))
          }
        }
      })
      .catch((e) => {
        if (live) fail(note(e))
      })
    return () => {
      live = false
    }
  }, [edit, attempt, proposal])
  useEffect(() => {
    if (!q.trim() || kind !== "chat") return
    let live = true
    const timer = setTimeout(() => {
      request<{ ids: string[] }>(shoot, "search", { query: q.trim() })
        .then((r) => {
          if (live) results({ q, ids: r.ids })
        })
        .catch((e) => {
          if (live) fail(note(e))
        })
    }, 160)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [shoot, q, kind])
  async function run(action: () => Promise<void>) {
    work(true)
    fail("")
    try {
      await action()
    } catch (e) {
      fail(note(e))
    } finally {
      work(false)
    }
  }
  function choose(k: Kind, p = "") {
    tab(k)
    filter(p)
    search("")
    archive(false)
    confirm(undefined)
    fail("")
  }
  function change(row: Entry, action: "pin" | "archive" | "delete") {
    void run(async () => {
      const { id, version } = row
      if (action === "delete") {
        await request(shoot, action, { id, version, confirm: true })
        confirm(undefined)
        await book.load()
        return
      }
      const updated = await request<Entry>(shoot, action, {
        id,
        version,
        value: !(action === "pin" ? row.pinned : row.archived),
      })
      book.update(updated)
      if (id === book.current.id && updated.archived) start(fresh())
      else if (action === "archive" && book.context.layers.some((layer) => layer.id === id))
        refresh(book.current)
    })
  }
  async function save(row: Entry, examples: (Example | { upload: string })[]) {
    await run(async () => {
      const { id, version, kind, title, setup } = row
      const saved = await request<Entry>(shoot, "save", {
        id,
        version,
        kind,
        title: title.trim(),
        setup: { ...setup, examples },
        events: [],
      })
      book.update(saved)
      if (id === book.current.id || book.context.layers.some((layer) => layer.id === id)) {
        refresh(id === book.current.id ? saved : book.current)
        return
      }
      if (!version) {
        start(withParent(saved))
        return
      }
      if (edit) close()
      else configure(undefined)
    })
  }
  function select(row: Entry) {
    if (row.kind === "agent") {
      start(withParent(row))
      return
    }
    if (row.kind === "project") {
      choose("chat", row.id)
      return
    }
    if (row.id === book.current.id) {
      close()
      return
    }
    void run(async () => {
      const { events, ...chat } = await book.open(row.id)
      if (chat.archived) throw Error("Restore this conversation first.")
      start(chat, events, false, chat.frame)
    })
  }
  const items = book.items
  const reviews = items.filter(item => item.draft && item.kind === "chat" && !item.archived)
  const index = new Map(items.map((row) => [row.id, row]))
  const byFrame = new Map(frames.map((f) => [f.id, f]))
  const totals = new Map<string, number>()
  for (const row of items)
    if (row.kind === "chat" && row.setup.project && !row.archived)
      totals.set(row.setup.project, (totals.get(row.setup.project) ?? 0) + 1)
  const currentProject = index.get(project)
  const rows = items
    .filter(
      (e) =>
        e.kind === kind &&
        !!e.archived === archived &&
        (!project || e.setup.project === project) &&
        (!q.trim() ||
          [e.title, e.summary, e.setup.instructions]
            .join(" ")
            .toLowerCase()
            .includes(q.trim().toLowerCase()) ||
          (hits?.q === q && hits.ids.includes(e.id))),
    )
    .sort((a, b) => b.pinned - a.pinned || b.updated - a.updated)
  function create() {
    if (kind === "chat") start(currentProject ? withParent(currentProject) : fresh())
    else configure(fresh(kind))
  }
  const title = draft
    ? draft.kind === "chat"
      ? "Chat settings"
      : (draft.version ? "Edit " : "New ") + names[draft.kind]
    : resumeReview
      ? "Saved reviews"
      : "Conversations"
  function back() {
    if (busy) return
    if (draft && !edit) {
      configure(undefined)
      fail("")
    } else close()
  }
  return (
    <Modal
      wide
      open
      title={title}
      testId="studio-conversations"
      onOpenChange={(v) => {
        if (!v) back()
      }}
      focusTitle
      onKeyDown={(e) => e.stopPropagation()}
    >
      <div className="nb-shell">
        <button className="nb-close" aria-label="Close conversations" disabled={busy} onClick={back}>
          <X />
        </button>
        {error && (
          <div role="alert">
            {error}{" "}
            {!ready && (
              <button
                onClick={() => {
                  fail("")
                  reload((n) => n + 1)
                }}
              >
                Retry
              </button>
            )}
          </div>
        )}
        {draft && book.profileError && (
          <p role="alert">Studio profiles couldn’t load. Your saved chats are still available.</p>
        )}
        {!ready && !error && <p>Opening local history…</p>}
        {ready && resumeReview && (
          <div className="nb-list nb-reviews">
            {!reviews.length ? (
              <div className="nb-zero">
                <History />
                <strong>No unfinished reviews in this shoot</strong>
                <p>When you close a batch review, choose “Save and close” to return to your choices later.</p>
              </div>
            ) : reviews.map(row => {
              const draft = row.draft!
              const photo = row.frame && byFrame.get(row.frame)
              return (
                <div className="nb-row" key={row.id}>
                  <button
                    className="nb-open"
                    disabled={busy}
                    aria-label={"Resume review in " + row.title}
                    onClick={() => void run(async () => {
                      const { events, ...chat } = await book.open(row.id)
                      if (chat.archived || chat.version !== row.version)
                        throw Error("Reopen saved reviews to check the latest changes.")
                      await resumeReview({ ...chat, draft }, events)
                    })}
                  >
                    <span>{photo ? <img alt="" src={previewUrl(photo.id)} loading="lazy"/> : <History/>}</span>
                    <span>
                      <strong>{row.title}</strong>
                      <small>{draft.count} photos · {draft.chosen} chosen · {draft.skipped} skipped</small>
                    </span>
                    <span>Resume</span>
                    <ChevronRight/>
                  </button>
                </div>
              )
            })}
            {!!reviews.length && <p role="status">{busy ? "Checking photos and instructions…" : "Studio will recheck your choices. Nothing is applied until you confirm."}</p>}
          </div>
        )}
        {ready && !resumeReview &&
          (draft ? (
            <SetupForm
              key={draft.id}
              {...{ draft, items, shoot, frames, save, busy, back }}
              profiles={book.profiles}
            />
          ) : (
            <>
              <div className="nb-tools">
                <div className="nb-switch">
                  {(["chat", "project", "agent"] as const).map((k) => (
                    <button key={k} aria-pressed={k === kind} onClick={() => choose(k)}>
                      {k === "agent" ? "Assistants" : k === "chat" ? "Chats" : "Projects"}
                    </button>
                  ))}
                </div>
                <button className="nb-action" disabled={busy} onClick={create}>
                  <Plus />
                  New {names[kind]}
                </button>
              </div>
              <div className="nb-search">
                {currentProject && (
                  <button aria-label="All chats" onClick={() => choose("chat")}>
                    <ArrowLeft />
                    {currentProject.title}
                  </button>
                )}
                <label>
                  <Search />
                  <input
                    maxLength={96}
                    placeholder={
                      kind === "chat" ? "Search chats and messages" : "Search " + names[kind] + "s"
                    }
                    aria-label="Search history"
                    value={q}
                    onChange={(e) => search(e.target.value)}
                  />
                </label>
                <button
                  aria-pressed={archived}
                  title="Archived"
                  aria-label="Archived"
                  onClick={() => {
                    archive(!archived)
                    confirm(undefined)
                  }}
                >
                  <Archive />
                </button>
              </div>
              <div className="nb-list" key={kind + project + archived}>
                {rows.map((row) => {
                  const p = index.get(row.setup.project || row.setup.agent)
                  const f = row.frame && byFrame.get(row.frame)
                  const example = row.setup.examples[0]
                  const chats = totals.get(row.id) || 0
                  const subtitle =
                    row.kind === "project"
                      ? [chats + (chats === 1 ? " chat" : " chats"), row.setup.instructions]
                          .filter(Boolean)
                          .join(" · ")
                      : row.kind === "agent"
                        ? row.setup.instructions || (row.setup.seed ? styleText(row.setup.seed.changes) : "Start a chat")
                        : row.draft ? "Review saved · " + row.draft.count + " photos" : row.summary || "Start a conversation"
                  return (
                    <div key={row.id} className="nb-row" data-current={row.id === book.current.id}>
                      <button className="nb-open" disabled={busy || archived} onClick={() => select(row)}>
                        <span>
                          {f ? (
                            <img loading="lazy" alt="" src={previewUrl(f.id)} />
                          ) : example ? (
                            <img loading="lazy" alt="" src={src(shoot, { ...example, owner: row.id })} />
                          ) : row.kind === "project" ? (
                            <Folder />
                          ) : row.kind === "agent" ? (
                            <Sparkles />
                          ) : (
                            <MessagesSquare />
                          )}
                        </span>
                        <span>
                          <strong>
                            {!!row.pinned && <Pin />}
                            {row.title}
                          </strong>
                          <small>
                            {p && p.title + " · "}
                            {subtitle}
                          </small>
                        </span>
                      </button>
                      {remove === row ? (
                        <>
                          <button onClick={() => confirm(undefined)}>Cancel</button>
                          <button disabled={busy} onClick={() => change(row, "delete")}>
                            Delete chat
                          </button>
                        </>
                      ) : (
                        <>
                          {!archived && (
                            <>
                              <time>
                                {new Date(row.updated).toLocaleDateString(undefined, {
                                  month: "short",
                                  day: "numeric",
                                })}
                              </time>
                              <button
                                disabled={busy}
                                title={row.pinned ? "Unpin" : "Pin"}
                                aria-label={(row.pinned ? "Unpin " : "Pin ") + row.title}
                                onClick={() => change(row, "pin")}
                              >
                                <Pin />
                              </button>
                              <button
                                disabled={busy}
                                title="Settings"
                                aria-label={"Edit " + row.title}
                                onClick={() => configure(row)}
                              >
                                <Pencil />
                              </button>
                            </>
                          )}
                          <button
                            disabled={busy}
                            title={archived ? "Restore" : "Archive"}
                            aria-label={(archived ? "Restore " : "Archive ") + row.title}
                            onClick={() => change(row, "archive")}
                          >
                            {archived ? <ArchiveRestore /> : <Archive />}
                          </button>
                          {archived && kind === "chat" && (
                            <button aria-label={"Delete " + row.title} onClick={() => confirm(row)}>
                              <Trash2 />
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  )
                })}
                {!rows.length && (
                  <div className="nb-zero">
                    {kind === "chat" ? <MessagesSquare /> : kind === "project" ? <Folder /> : <Sparkles />}
                    <strong>
                      {q
                        ? "No matches"
                        : archived
                          ? "Nothing archived"
                          : kind === "agent"
                            ? "Your own editing assistant"
                            : kind === "project"
                              ? "One brief, several conversations"
                              : "A place to pick up where you left off"}
                    </strong>
                    <p>
                      {q
                        ? "Try a different phrase."
                        : archived
                          ? "Archived items will appear here."
                          : kind === "agent"
                            ? "Bring your style, examples and guidance to any shoot."
                            : kind === "project"
                              ? "Group chats around a set of photos, a look or a client request."
                              : "Chats are saved on this Mac as you work."}
                    </p>
                  </div>
                )}
              </div>
              <div className="nb-bottom">
                <small>
                  {kind === "agent" ? "Available across shoots" : name || "Library chats"} · On this Mac
                </small>
                {kind === "chat" && (
                  <button disabled={busy} onClick={() => start(fresh(), [], true)}>
                    <EyeOff />
                    Temporary chat
                  </button>
                )}
              </div>
            </>
          ))}
      </div>
    </Modal>
  )
}

function SetupForm({
  draft,
  items,
  shoot,
  frames,
  profiles,
  save,
  busy,
  back,
}: {
  draft: Entry
  items: Entry[]
  shoot: string
  frames: Frame[]
  profiles: Look[]
  save: (row: Entry, photos: (Example | { upload: string })[]) => Promise<void>
  busy: boolean
  back: () => void
}) {
  const [title, name] = useState(draft.title)
  const [setup, set] = useState(draft.setup)
  const [photos, change] = useState<(Example | { upload: string })[]>(setup.examples)
  const [error, fail] = useState("")
  const [loading, work] = useState(false)
  const [filter, search] = useState("")
  const [library, libraryPhotos] = useState<Library>()
  const [tab, pick] = useState(draft.kind === "agent" || !shoot ? "looks" : "shoot")
  const [limit, more] = useState(12)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    let live = true
    if (tab === "looks")
      api<Library>("/studio/looks")
        .then((data) => {
          if (live) libraryPhotos(data)
        })
        .catch((e) => {
          if (live) fail(note(e))
        })
    return () => {
      live = false
    }
  }, [tab])
  function select(k: string) {
    pick(k)
    search("")
    more(12)
  }
  function patch(cfg: Partial<Setup>) {
    set((prev) => ({ ...prev, ...cfg }))
  }
  function add(item: Example) {
    const index = photos.findIndex((p) => "id" in p && p.kind === item.kind && p.id === item.id)
    if (index >= 0) change(photos.filter((_, i) => i !== index))
    else if (photos.length < 6) change([...photos, item])
  }
  async function upload(files: File[]) {
    fail("")
    if (!files.length) return
    if (files.length + photos.length > 6) {
      fail("Choose up to six photos.")
      return
    }
    work(true)
    try {
      const batch = []
      for (const f of files) batch.push({ upload: await read(f) })
      change([...photos, ...batch])
    } catch (e) {
      fail(note(e))
    } finally {
      work(false)
    }
  }
  const options = (kind: Kind) => items.filter((e) => e.kind === kind && !e.archived)
  const choices =
    tab === "shoot"
      ? frames
          .filter(
            (f) =>
              f.edited &&
              f.pick !== -1 &&
              !f.misfire &&
              f.filename.toLowerCase().includes(filter.toLowerCase()),
          )
          .map((f) => ({ id: f.id, kind: "frame" as const, label: f.filename }))
      : (library?.photos || []).map((p, i) => ({
          id: p.id,
          kind: "look" as const,
          label: "Library example " + (i + 1),
        }))
  const scope = resolve({ ...draft, setup }, items)
  const inheritedProfile = profiles.find((p) => p.id === scope.profile)
  const understood = [styleText(scope.changes), scope.histogram && "Show histogram"]
    .filter(Boolean)
    .join(" · ")
  const agent = draft.kind === "agent"
  const links = scope.layers.slice(0, -1)
  const inherited = links
    .slice()
    .reverse()
    .flatMap((item) => item.setup.examples.map((x) => ({ ...x, owner: item.id })))
  const parsed = interpret(setup.instructions)
  const notes = parsed.notes.filter((n) => !parsed.blocked.includes(n))
  const held = heldNames(scope.preserve)
  const cue = ["Light and airy", "Warm", "Soft skin", "Keep white balance", "Show histogram"]

  const unsaved = draft.kind === "chat" && !draft.version
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (title.trim() && !busy && !loading) void save({ ...draft, title, setup }, photos)
      }}
    >
      <div className="nb-columns">
        <fieldset disabled={busy || loading} className="nb-fields">
          <label>
            Name
            <input
              aria-label="Name"
              required
              maxLength={96}
              value={title}
              placeholder={
                agent
                  ? "Portrait assistant"
                  : draft.kind === "chat"
                    ? "Name this conversation"
                    : "Wedding portraits"
              }
              onChange={(e) => name(e.target.value)}
            />
          </label>
          {draft.kind === "chat" && (options("project").length > 0 || setup.project) && (
            <label>
              Project
              <select
                aria-label="Project"
                value={setup.project}
                onChange={(e) => patch({ project: e.target.value })}
              >
                <option value="">No project</option>
                {options("project").map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
                {setup.project && !scope.project && (
                  <option value={setup.project} disabled>
                    Archived project
                  </option>
                )}
              </select>
            </label>
          )}
          {!agent && (options("agent").length > 0 || setup.agent) && (
            <label>
              Assistant
              <select
                aria-label="Assistant"
                value={setup.agent}
                onChange={(e) => patch({ agent: e.target.value })}
              >
                <option value="">{scope.project?.setup.agent ? "Use project assistant" : "Studio"}</option>
                {options("agent").map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
                {setup.agent && !scope.agent && (
                  <option value={setup.agent} disabled>
                    Archived assistant
                  </option>
                )}
              </select>
            </label>
          )}
          {agent && setup.seed && (
            <details className="nb-understood sca-edit">
              <summary>Adjustments from {setup.seed.origin === "preview" ? "a preview" : "an applied edit"}</summary>
              {Object.entries(setup.seed.changes).map(([k,n]) => (
                <p key={k}>{preference(k,n,true)}</p>
              ))}
              {!!setup.seed.held.length && <p>Keep {heldNames(setup.seed.held)}</p>}
              <p>Written instructions can replace an adjustment. Protected settings stay fixed.</p>
              <button type="button" onClick={() => patch({seed:null})}>Remove saved adjustments</button>
            </details>
          )}
          {agent && !setup.seed && draft.setup.seed && (
            <button type="button" onClick={() => patch({seed:draft.setup.seed})}>Restore saved adjustments</button>
          )}
          <label>
            Instructions
            <textarea
              rows={3}
              maxLength={1600}
              placeholder="Warm and bright. Protect highlights. Soft skin."
              value={setup.instructions}
              onChange={(e) => patch({ instructions: e.target.value })}
            />
          </label>
          <div className="nb-reading" aria-live="polite">
            {!!scope.blocked.length && (
              <p className="nb-issue">
                Preview paused · Rephrase “{scope.blocked[0]}”. Try “Keep white balance” or “Light only”.
              </p>
            )}
            {held && (
              <strong className="nb-keep">
                <LockKeyhole />
                Keep · {held}
              </strong>
            )}
            {understood && <span>{understood}</span>}
            {notes.length > 0 && <p>Notes only · {notes.join(" · ")}</p>}
          </div>
          <details className="nb-understood">
            <summary>
              {links.length ? "Style phrases and inherited settings" : "Style phrases to try"}
            </summary>
            <div className="nb-cues">
              {cue.map((word) => (
                <button
                  key={word}
                  type="button"
                  disabled={setup.instructions.length + word.length + 3 > 1600}
                  onClick={() =>
                    patch({
                      instructions:
                        [setup.instructions.trim().replace(/[.!]+$/, ""), word].filter(Boolean).join(". ") +
                        ".",
                    })
                  }
                >
                  {word}
                </button>
              ))}
            </div>
            <p>
              Separate ideas with periods. “Keep color” holds white balance, vibrance and saturation. “Soft
              skin” reduces texture and clarity across the photo.
            </p>
            {links.map(
              (e) =>
                e.setup.instructions && (
                  <p key={e.id}>
                    {e.title} · {e.setup.instructions}
                  </p>
                ),
            )}
          </details>
          <label>
            Editing profile
            <select
              aria-label="Editing profile"
              value={setup.profile}
              onChange={(e) => patch({ profile: e.target.value })}
            >
              <option value="">
                {!setup.profile && scope.profile
                  ? "Inherited · " + (inheritedProfile ? profile(inheritedProfile) : "Unavailable")
                  : links.length
                    ? "Inherit profile"
                    : "Use current edit"}
              </option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {profile(p)}
                </option>
              ))}
              {setup.profile && !profiles.some((p) => p.id === setup.profile) && (
                <option value={setup.profile} disabled>
                  Profile unavailable
                </option>
              )}
            </select>
          </label>
          <label>
            Editing help
            <select
              aria-label="Editing help"
              value={setup.level}
              onChange={(e) => patch({ level: e.target.value as Setup["level"] })}
            >
              <option value="">{links.length ? "Inherit guidance" : "Use app settings"}</option>
              {Object.entries(levels).map(([id, l]) => (
                <option key={id} value={id}>
                  {l[0]}
                </option>
              ))}
            </select>
          </label>
        </fieldset>
        <fieldset disabled={busy || loading} className="nb-photos">
          <div>
            <strong>Example photos</strong>
            <small>
              {photos.length} of 6 added{inherited.length ? " · " + inherited.length + " inherited" : ""}
            </small>
          </div>
          <p>
            {agent
              ? "These references are available in every shoot."
              : "Choose a photo to match instead of the profile."}{" "}
            Imports stay on this Mac.
          </p>
          {photos.length > 0 && (
            <div className="nb-gallery nb-chosen">
              {photos.map((p, i) => (
                <button
                  type="button"
                  key={i}
                  aria-label={"Remove example " + (i + 1)}
                  onClick={() => change(photos.filter((_, j) => j !== i))}
                >
                  <img
                    alt=""
                    src={
                      "upload" in p
                        ? "data:image/jpeg;base64," + p.upload
                        : src(shoot, { ...p, owner: draft.id })
                    }
                  />
                  <X />
                </button>
              ))}
            </div>
          )}
          <input
            type="file"
            aria-label="Choose example files"
            hidden
            accept="image/jpeg,image/png,image/webp"
            ref={input}
            multiple
            onChange={(e) => {
              void upload(Array.from(e.target.files || []))
              e.target.value = ""
            }}
          />
          <button
            type="button"
            className="nb-import"
            disabled={photos.length >= 6}
            onClick={() => input.current?.click()}
          >
            <ImagePlus />
            {loading ? "Reading photos…" : "Add from Mac"}
          </button>
          {error && <p role="alert">{error}</p>}
          {!agent && shoot && (
            <div className="nb-switch">
              <button type="button" aria-pressed={tab === "shoot"} onClick={() => select("shoot")}>
                This shoot
              </button>
              <button type="button" aria-pressed={tab === "looks"} onClick={() => select("looks")}>
                Look Library
              </button>
            </div>
          )}
          {tab === "shoot" && frames.length > 12 && (
            <input
              aria-label="Find edited photo"
              value={filter}
              onChange={(e) => {
                search(e.target.value)
                more(12)
              }}
              placeholder="Find by filename"
            />
          )}
          {choices.length ? (
            <div className="nb-gallery">
              {choices.slice(0, limit).map(({ label, ...item }) => {
                const active = photos.some((x) => "id" in x && x.kind === item.kind && x.id === item.id)
                return (
                  <button
                    type="button"
                    key={item.id}
                    aria-label={"Choose " + label}
                    title={label}
                    aria-pressed={active}
                    disabled={photos.length >= 6 && !active}
                    onClick={() => add(item)}
                  >
                    <img loading="lazy" alt="" src={src(shoot, { ...item, owner: draft.id })} />
                    {active && <Check />}
                  </button>
                )
              })}
            </div>
          ) : (
            <p>
              {tab === "shoot"
                ? "No matching edited photos."
                : library
                  ? "No references in your Look Library."
                  : "Opening Look Library…"}
            </p>
          )}
          {choices.length > limit && (
            <button type="button" onClick={() => more((n) => n + 12)}>
              Show more
            </button>
          )}
          {inherited.length > 0 && (
            <>
              <small>Inherited examples</small>
              <div className="nb-gallery">
                {inherited.map((p) => (
                  <img alt="" key={p.owner + p.id} src={src(shoot, p)} />
                ))}
              </div>
            </>
          )}
        </fieldset>
      </div>
      <div className="nb-bottom">
        <small>
          {agent ? "Reusable across shoots" : "Only in this " + (shoot ? "shoot" : "library")} · Preview
          before applying
        </small>
        <button type="button" disabled={busy} onClick={back}>
          Cancel
        </button>
        <button
          className="nb-action"
          type="submit"
          disabled={!title.trim() || busy || loading || scope.missing}
        >
          {busy ? "Saving…" : draft.version || unsaved ? "Save changes" : "Create & start chat"}
        </button>
      </div>
    </form>
  )
}
